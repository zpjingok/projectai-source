# LC5-EVO-D1.2.1 / CAL-REV1 — Independent Local RedTeam Review

- **Local RedTeam Verdict**: `PASS_LOCAL_REDTEAM`
- **Card / Batch**: `CAL-REV1` / `LC5-EVO-D1.2.1` (`S_SYNTHETIC_TOOL_REMEDIATION`, `0` scientific votes)
- **Auditor**: `reviewer-redteam-cal` (fresh zero-context independent auditor under `D-88` physical dual-isolation)
- **Prior Seal**: `work/evo_cal_rev1_v1/REDTEAM_PRIOR_SEAL.json` (`12,032` B, SHA-256 `9ea08453785405023caee301ab0ecd444f5a1527053a2646ce7365709e6f16a4`), sealed at `2026-12-19T05:43:34Z` strictly BEFORE reading, listing, or touching any builder file inside `work/evo_cal_rev1_v1/` and without reading the swarm board.
- **Work Directory**: `work/evo_cal_rev1_v1`
- **Terminal State**: `NEXT_NONE`

## 1. Evidence Classification Summary

Every finding in this review is classified under the four mandatory audit tiers (`REPLAYED`, `ARTIFACT_ONLY`, `DOCUMENT_ONLY`, `UNVERIFIED`):

| Audit Area | Evidence Tier | Result | Concise Basis |
|---|---|---|---|
| Frozen Dual Contracts (`D1_2_1_CLOSE.md`, `D1_2_1_ANTIGRAVITY.md`) | `REPLAYED` | PASS | Exact byte & SHA-256 parity across repo `handoff/`, outer `contract/`, and ZIP `contract/` (`1d396491...`, `7296d0f0...`). |
| `RT-CAL-CE-01` (Independent Wilson 95% & Invalid-Round Re-implementation) | `REPLAYED` | PASS (18/18) | From-scratch pure-Python Wilson 95% (`N=2000, z=1.95996398454`) matched `src/calibration_v2.py` to `<1e-15` across all 8 integer boundaries (`126/127/173/174`, `1564/1565/1635/1636`) plus 10 malformed/invalid round cases (`INVALID`). |
| `RT-CAL-CE-02` (Fake Marginal-Joint & Fixed-Ratio 2.5:1 vs Coherent 2-Param) | `REPLAYED` | PASS | Live calls rejected 1-param 2-target, fixed `2.5:1`, uncertified coherence, and separate marginal pairs as `HOLD_JOINT_UNVERIFIED` with separated marginal diagnostics; independent invertible coherent 2-param generator converged in 2 cycles (`<=4`) and passed confirm (`rel_SE=0.003288 <= 0.010`, `max_err=0.005784 <= 0.020`) and formal (`max_err=0.005111 <= 0.025`). |
| `RT-CAL-CE-03` (Persistent Formal Lock Across Fresh Subprocess Restart) | `REPLAYED` | PASS | Live formal run wrote on-disk lock & receipt; brand-new `/usr/bin/python3 -I -B` subprocess rerun was blocked (`FORMAL_LOCK_RERUN_BLOCKED`) with lock & receipt SHA-256 unchanged; fresh subprocess read-only replay returned `replay_ok=True` with `0` new draws. |
| `RT-CAL-CE-04` (Post-Rehash Semantic Tamper Attacks) | `REPLAYED` | PASS (4/4 caught) | Unpacked ZIP copy mutated in 4 ways (flip `CE-09` + rerender `REPORT.md` + rehash; flip Wilson `null_127` + rehash; tamper `audit.json` subtotal + rehash; tamper `MAIN_SCALAR_G1` count + rehash); all 4 failed `verify.py --public` with exit code `1`. |
| `RT-CAL-CE-05` (Direct Live Adversarial Calibration Mechanics + Edge Probes) | `REPLAYED` | PASS (9/9) | Verified pairwise-disjoint 3-stage seeds & collision/historical blocking; symmetric `1.000` center; precision-only ladder `[256, 512, 1024, 2048, 4096]`; best-iter retention with earliest tie-break; `0.92` unreachable `HOLD` & `4096` high-variance `HOLD`; confirm sizing (`256/256/1280`), drift `HOLD` without reselection, `ConfirmReuseError`; formal drift (`0.013664/0.015`, `1.035`) -> `INJECTION_DRIFT_HOLD`, null `174/2000` `FAIL` + drift preserves `FAIL`, `1999` rounds + drift preserves `INVALID`; exact `r=1.000` with `1552/2000` -> `FAIL`; negative monotone direction `(-1,)` and `NaN` effect handling. |
| `RT-CAL-CE-06a` (Double Clean Empty-Dir Replay & Stdlib AST Audit) | `REPLAYED` | PASS | Unpacked `CAL-REV1_REVIEW.zip` into two fresh empty directories under `work/evo_cal_rev1_v1/tmp/`; `/usr/bin/python3 -I -B verify.py --public` and `--tamper-test` produced byte-identical stdout, `0` stderr/warnings, byte-exact `REPORT.md` rerender, and `0` non-stdlib imports across all `8` `.py` files against Python 3.9.6 stdlib whitelist. |
| `RT-CAL-CE-06b` (Git Anchors, Protected Locks, Private Commitments & Trace) | `REPLAYED` | PASS | Verified `HEAD == 59d6080a...` (`32` governance/contract files over `8d65cf6a...`, `0` scientific packages / ledger / `core_v1` touched), `e08_backtest/core_v1/FROZEN.sha256` static `11/11 OK`, `runs/evolution_ledger.jsonl` unchanged (`345` lines, `245,951` B, `00ce1ee7...`), `11/11` `evidence/audit.json` local/private SHA-256 commitments match disk, and `private_local/raw_access_trace.jsonl` (`124` events: `116` allowed, `8` denied_expected_sentinel, `0` denied_unexpected) matches public `by_phase` and `by_category` tables exactly with `0` real market `.parquet`, hand-drawn, or locked-zone opens. |
| `RT-CAL-CE-06c` (Public/Local Separation & Sanitization Regex Scan) | `REPLAYED` | PASS | All `17` ZIP members match outer public files byte-for-byte with `0` local-only leaks, `0` symlinks, `0` `..` / absolute paths, `0` prohibited binaries, and `0` host paths / personal usernames / emails / secrets / raw access trace payloads across all generated public files and RedTeam deliverables (see Advisory 2 regarding frozen verbatim `D1_2_1_CLOSE.md`). |
| Historical Static Engine Defect Claims (`pkg03/ev16/ev14`) | `ARTIFACT_ONLY` | VERIFIED_HASH | Confirmed exact SHA-256 hashes (`916730cb...`, `285f5e31...`, `033d1345...`) and `0` imports/executions in `raw_access_trace.jsonl`; full re-audit of historical engine internals is outside CAL-REV1 runtime scope. |
| CP-5 Signoff Reference (`CP5_GEMINI_REVISION_REVIEW.md §D`) | `DOCUMENT_ONLY` | VERIFIED_REF | Confirmed `NO_CANDIDATE`, `RESEARCH_ONLY`, and `8d65cf6a` reference string present in repo handoff document; no new authority derived from CP-5. |
| Cloud GitHub Verification, Remote Push Parity, Host External Caches, Downstream Scientific Cards | `UNVERIFIED` | OUT_OF_SCOPE | Not executed in local RedTeam pass (see Section 5). |

## 2. Detailed Adversarial Findings (`RT-CAL-CE-01` .. `RT-CAL-CE-06`)

### `RT-CAL-CE-01` — Independent Wilson 95% & Invalid-Round Re-implementation (`REPLAYED` / PASS)
- Re-implemented exact two-sided Wilson 95% interval (`N=2000`, `z=1.95996398454`) independently without importing `calibration_v2.py`.
- All 8 integer boundary counts agreed exactly in both verdict and floating-point bounds (`|diff| < 1e-15`):
  - Null (`0.075`): `126 -> PASS`, `127 -> HOLD`, `173 -> HOLD`, `174 -> FAIL`.
  - Power (`0.800`): `1564 -> FAIL`, `1565 -> HOLD`, `1635 -> HOLD`, `1636 -> PASS`.
- All 10 malformed cases (`N=1999`, `N=2001`, `k=-1`, `k=2001`, `bool`, `float`) returned strict `INVALID` without backfilling or resampling.

### `RT-CAL-CE-02` — Fake Marginal-Joint & Fixed-Ratio 2.5:1 Attack (`REPLAYED` / PASS)
- Live calls to `src/calibration_v2.py` confirmed:
  - 1-parameter spec targeting 2 components -> `HOLD_JOINT_UNVERIFIED` (`SINGLE_PARAM_CANNOT_CALIBRATE_TWO_TARGETS`, `joint_verified=False`).
  - 2-parameter spec with fixed `2.5:1` coupled generator -> `HOLD_JOINT_UNVERIFIED` (`JOINT_COORD_1_UNREACHABLE`, `joint_verified=False`, `marginal_diagnostics_only` populated separately).
  - Uncertified coherence (`coherence_certified=False`) -> `HOLD_JOINT_UNVERIFIED` (`COHERENCE_UNVERIFIED`).
  - Separate marginal pass pair via `evaluate_marginal_only_submission` -> `HOLD_JOINT_UNVERIFIED` (`SEPARATE_MARGINAL_RUNS_NOT_JOINT`, `joint_verified=False`, marginal verdicts isolated).
  - Independent invertible coherent 2-parameter fixture (`E[e0]=0.015*(0.85*t0+0.15*t1)`, `E[e1]=0.025*(0.20*t0+0.80*t1)`) converged in `2` alternating cycles (`<= 4`), passed confirm (`max_rel_se=0.003288`, `max_abs_rel_err=0.005784`), and passed formal (`max_abs_rel_err=0.005111`, `verdict=PASS`, `pairwise_disjoint=True`).

### `RT-CAL-CE-03` — Persistent Formal Lock Reentry Across Subprocess Restart (`REPLAYED` / PASS)
- Executed a live formal run inside `work/evo_cal_rev1_v1/tmp/rt_audit_run/ce03_locks`, verifying `.lock.json` and `.receipt.json` creation via `O_CREAT | O_EXCL`.
- Launched a fresh `/usr/bin/python3 -I -B` subprocess attempting to rerun the same formal key -> deterministically blocked (`BLOCKED:FORMAL_LOCK_RERUN_BLOCKED`, exit `0` in test harness catching `FormalLockRerunError`), leaving both `.lock.json` and `.receipt.json` SHA-256 byte-identical on disk.
- Launched a second fresh subprocess executing `verify_formal_replay` -> returned `replay_ok=True` with `draws_executed_during_replay=0`.

### `RT-CAL-CE-04` — Post-Rehash Semantic Tamper Attacks (`REPLAYED` / PASS)
- Unpacked `CAL-REV1_REVIEW.zip` into 4 isolated scratch copies under `work/evo_cal_rev1_v1/tmp/`, mutated evidence, recomputed `ARTIFACT_MANIFEST.json` SHA-256s and byte sizes, and ran `/usr/bin/python3 -I -B verify.py --public`:
  1. Flipped `CE-09` (`1552 -> 1636`, `FAIL -> PASS`) + re-rendered `REPORT.md` + rehashed manifest -> **CAUGHT** (exit `1`: `Semantic mismatch: evidence/summary.json counterexamples != offline recomputation`).
  2. Flipped `CE-01` `null_127` (`HOLD -> PASS`) + rehashed manifest -> **CAUGHT** (exit `1`: semantic recomputation + `REPORT.md` mismatch).
  3. Mutated `evidence/audit.json` `by_phase.init.allowed` (`+5`) + rehashed manifest -> **CAUGHT** (exit `1`: `Audit access_summary mutually exclusive subtotal conservation failed`).
  4. Mutated `MAIN_SCALAR_G1.formal_nominal_reject_count` (`1751 -> 1752`) + rehashed manifest -> **CAUGHT** (exit `1`: `saved=1752 vs recomputed=1751`).

### `RT-CAL-CE-05` — Direct Live Adversarial Calibration Mechanics (`REPLAYED` / PASS)
- **3-Stage Seed Isolation**: Cross-stage collision, intra-stage duplicate, and forbidden historical seed reuse all raised `SeedCollisionError`; `assert_pairwise_disjoint()` verified disjoint sets.
- **Symmetric Center & Precision-Only Ladder**: `TARGET_CENTER == 1.0` (no `1.03` bias); `PRECISION_LADDER == (256, 512, 1024, 2048, 4096)`. Dead-on `r=1.000` with high SD escalated `[256, 512, 1024]`, whereas far-off `r=0.50` with low SD stopped at `[256]`, confirming escalation is strictly precision-driven.
- **Best-Iteration Retention & Earliest Tie-Break**: On an adversarial deterministic response where iter 1 (`|r-1|=0.020`) tied iter 2 (`|r-1|=0.020`) and iters 3..6 degraded (`0.050`), `calibrate_scalar` retained iter `1` (`selected_differs_from_final=True`).
- **Unreachable & High-Variance HOLD**: Upper bound `0.92` returned `HOLD` (`PRECHECK_TARGET_UNREACHABLE_AT_BOUNDS`); `sigma=0.05` exhausted `4096` draws and returned `HOLD` (`PRECHECK_LO_HOLD_PRECISION_UNMET`).
- **Confirm Sizing & Single-Shot HOLD**: `size_confirm_rounds` returned exact multiples of `256` (`256`, `256`, `1280`); confirm drift (`1.030`) returned `HOLD` (`CONFIRM_DRIFT_HOLD`) without reselection; second confirm attempt raised `ConfirmReuseError`.
- **Formal Drift & Non-Masking**: `0.013664/0.015` low drift and `1.035` high drift returned `INJECTION_DRIFT_HOLD` on passing power gates; null `174/2000` with concurrent drift preserved `FAIL` (`drift_flagged=True`); `1999` rounds with concurrent drift preserved `INVALID` (`drift_flagged=True`); exact injection `r=1.000` with `1552/2000` power rejections returned strict `FAIL`.
- **Additional Edge Probes**: Decreasing `monotone_direction=(-1,)` converged cleanly to `READY_FOR_FORMAL`; `NaN` effect returned `HOLD` (`PRECHECK_LO_HOLD_NONFINITE_EFFECT`).

### `RT-CAL-CE-06` — Double Clean Replay, Governance, Private Local & Sanitization (`REPLAYED` / PASS)
- **Double Clean Replay**: Two fresh empty directories (`rt_replay_1`, `rt_replay_2`) under `work/evo_cal_rev1_v1/tmp/` produced byte-identical stdout (`{"error_count": 0, "errors": [], "mode": "public", "ok": true}` and `all_caught: true`), zero stderr/warnings, and byte-exact `REPORT.md` rerendering.
- **Stdlib-Only AST Audit**: All `8` `.py` files in the public bundle passed a strict Python 3.9.6 stdlib + local `src/` whitelist check (`0` third-party imports).
- **Protected & Git Anchors**:
  - `HEAD` = `59d6080ad8502ceb11b5fd4275b9fb189b57a737` directly above `8d65cf6abfd56ed9935862685aeca8825870b1b9`; exact `32`-file diff touches `0` historical scientific packages, `0` `runs/evolution_ledger.jsonl`, and `0` `e08_backtest/core_v1/`.
  - `e08_backtest/core_v1/FROZEN.sha256` verified statically `11/11 OK` (`test_core_v1.py` was opened read-only solely to hash its bytes during `protected_reconcile`, never imported or executed).
  - `runs/evolution_ledger.jsonl` unchanged: `345` lines, `245,951` B, SHA-256 `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`.
  - `git status --porcelain` shows `0` modifications outside `work/evo_cal_rev1_v1/`.
- **Private Local Reconciliation**: All `11/11` commitment SHA-256s in `evidence/audit.json` match files on disk. Independent parsing of `private_local/raw_access_trace.jsonl` (`124` events: `116` allowed, `8` denied_expected_sentinel, `0` denied_unexpected) matches public `by_phase` and `by_category` totals identically, with `0` real market `.parquet`, hand-drawn, or locked-zone opens. `private_local/counterexamples_full.json` and `private_local/main_workflows_full.json` reconcile exactly with `evidence/summary.json`.
- **Public/Local Separation & Sanitization**: `CAL-REV1_REVIEW.zip` contains exactly `17` members (`16` manifest files + `ARTIFACT_MANIFEST.json`), byte-for-byte identical to outer public files, with `0` local-only files, `0` `private_local/` or `tmp/` files, `0` symlinks, `0` `..`/absolute paths, and `0` prohibited binaries. Regex sanitization confirmed `0` host paths, `0` emails, `0` secrets, and `0` raw access trace payloads across all public files and RedTeam deliverables.

## 3. Non-Blocking Advisories

1. **Prior Run Lock Directory Retention (`private_local/formal_locks/`)**: `private_local/` contains `formal_locks/`, `formal_locks_run_001/`, and `formal_locks_run_002/` reflecting multiple builder executions logged in `ATTEMPT_LEDGER.jsonl`. Both `formal_locks_run_001` and `formal_locks_run_002` match all 3 current formal lock keys (`MAIN_SCALAR_G1`, `MAIN_NULL_N0`, `MAIN_JOINT_G2`) 3/3 `replay_ok=True`, whereas `formal_locks/` retains an earlier pre-final `MAIN_JOINT_G2` lock key. Strictly local-only (excluded from ZIP/Git) and consistent with non-destructive lock retention.
2. **Frozen Upstream Contract Verbatim Text**: `contract/D1_2_1_CLOSE.md` line 11 verbatim upstream text includes the repository owner slug (`1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775`); because the contract must remain byte-exact, this is expected and unchanged. All `15` other public files, `ARTIFACT_MANIFEST.json`, and all `3` RedTeam deliverables contain `0` personal identifiers.
3. **AST Audit Strength in `verify.py`**: `verify.py` enforces an explicit `FORBIDDEN_IMPORT_NAMES` blocklist; our RedTeam audit additionally confirmed compliance against a full Python 3.9.6 stdlib whitelist (`0` non-stdlib imports).

## 4. RedTeam Resource & Budget Accounting

- **RedTeam Script Execution Time**: `~34.5` s wall (`0.58` min) / `~0.90` s CPU (`0.00025` core-h), well inside RedTeam cap (`<= 12` min wall / `<= 0.40` core-h) and combined card cap (`60` min wall / `2.0` core-h; builder used `1.23` s wall / `0.00034` core-h).
- **GPU / Network / Real Data**: `0` GPU, `0` outbound network, `0` real market `.parquet` or hand-drawn files accessed.
- **Scratch Cleanup**: All temporary replay, tamper, and lock directories created under `work/evo_cal_rev1_v1/tmp/` were deleted after verification (`tmp/` empty).

## 5. Known Gaps & Unverified Scope (`UNVERIFIED`)

- **Downstream Scientific Cards**: `CAL-REV1` validates only the synthetic statistical calibration tool (`src/calibration_v2.py`) and its state machine/gates. It does **not** calibrate, execute, or prove passing outcomes for `EV10R`, `W20`, `H20-A`, `H20-B`, `W23-G0`, `V43-REV1`, or any downstream scientific card.
- **Real Market / External Host Scope**: `0` real market bars, real feature matrices, or real trading streams were tested. Host-level OS/interpreter caches outside the repository are uncontrollable and unverified.
- **Remote Cloud Verification**: Staging, commit/push to `origin/codex/stop-r2p1-closure-archive`, remote commit fetch parity, and independent cloud Gemini verification remain unexecuted and outside `reviewer-redteam-cal` write scope.
