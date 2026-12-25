# CHANGELOG — `work/evo_pkg03_ev10_11_12_v1/` (CP-3 / Container 3B / Package 03)

Every code change after the copy of the sealed U20 sources is logged here (ADV-RT-U20-05). An incomplete or
superseded run is never logged as `SEALED_OK`; superseded evidence is preserved under `evidence/superseded/`.

## H — Upfront hardening of the copied `src/core_v2/` (before any data read, 07:12–07:16Z)

- `H-01` `ADV-CP2-GEM-01` + `ADV-RT-U20-03`: `core_v2/data.py` `REPO_ROOT` is now `locate_repo_root_fail_closed()`
  (fixed depth `<repo>/work/<sandbox>/src/core_v2` AND markers `AGENTS.md` + `work/`); otherwise `None`, and
  `require_repo_root()` raises. No fall-open to an arbitrary ancestor. `load_bars_parquet_subprocess(repo_root=None)`
  calls `require_repo_root()`.
- `H-02` `ADV-RT-U20-03`: `core_v2/guards.py` `forbidden_token_hit()` — case-insensitive token match with a left
  alphanumeric boundary (rejects `Mt4_x`, `OOT-2025`, `vault2026`, `x_H20/`; keeps `DCE_lh2001`); added tokens
  `oot-2025`, `oot2025`, `vault-2026`, `vault2026`; whitelist normalisation strips only an exact leading `./`
  (`_strip_rel_prefix`) instead of `lstrip("./")`. Verified: 0 false positives over all 661 whitelisted parquet paths.
- `H-03` `ADV-RT-U20-02`: audit hook classifies every `open` / `os.listdir` / `os.scandir` path by BOTH its lexical
  `normpath` and its `os.path.realpath`; the stricter outcome wins (a `/tmp` symlink into `e08_backtest/` is denied
  as `locked_domain`; a sandbox symlink escaping to another repo path is denied). `os.symlink` / `os.link` are
  always denied; `os.remove` / `os.rename` / `os.rmdir` / `shutil.rmtree` are allowed only inside the sandbox or
  the temp dir. The sealed `work/evo_u20_mother_baseline_v1/` is locked except explicitly registered read-only
  artifacts. Proven by live sentinel probes in `evidence/panel_manifest.json` (incl. a pre-hook `/tmp` symlink).
- `H-04` `SANDBOX_REL_DEFAULT` -> `work/evo_pkg03_ev10_11_12_v1`.
- `H-05` `ADV-RT-U20-04` + `ADV-CP2-GEM-02`: implemented in the new `src/verify_pkg03.py` (trace recomputation,
  cutoff checks, PROTOCOL-vs-evidence count cross-checks, `BLOCKED_` prefix on every `blocked_*` entry).

## C — Package-03 code changes after the first stage run

- `C-01` (07:29Z, before P0 run #1 completed; P0 does not use it) `pkg03_models.wf_fit_predict`: warm start along the
  ascending C grid inside each inner fold (same convex optimum, fewer Newton steps). Used only by P2 step 2a.
- `C-02` (07:30Z) `run_p2_pkg03.py`: removed a dead no-op line (`u20f = ... if False else None`). No behaviour change.
- `C-03` (07:29Z) `append_ledger_pkg03.py`: duplicate-append check compares the exact `kind` string (the previous
  suffix test could never match). Not yet executed at the time of the fix.
- `C-04` (07:34Z, after P0 run #1, BEFORE any P1 round) `run_p0_pkg03.py`: the B0 residual ICC used for the v3B latent
  variance shares is now computed on the directional single side `s=+1` exactly as U20 (`ADV-01C-RT-04`). P0 run #1
  pooled both sides, whose residuals cancel by construction (ICC −0.0067 -> clipped 0), which would have removed the
  cluster dependence from v3B. The pooled value is kept as a diagnostic.
- `C-05` (07:34Z, BEFORE any P1 round) `run_p0_pkg03.py`: EV11 drift bisection bounds `[0, 0.12]/[0, 0.2]` -> `[0, 0.3]/[0, 0.6]`
  (run #1 hit the upper bound).
- `C-06` (07:36Z, BEFORE any P1 round) `pkg03_p1_engine.generate_ev11_g2`: the EV11 P1 synthetic pace signal saturated in
  run #1 (macro ΔAUC plateau ≈ 0.021 for γ = 0.2 … 1.2, so the 2δ = 0.040 power environment was unreachable) because
  the base arm's `disp_4 / disp_16` revealed the pace latent. New generator: low `Lm ∈ [20, 32]` bars ago, trend leg of
  `k ∈ [4, Lm−16]` bars (pace latent), then flat consolidation, so the leg always ends ≥ 16 bars before `t` and the base
  displacement features are independent of `k` by construction. Probe (4 rounds each): γ = 0 / 0.05 / 0.1 / 0.2 ->
  macro ΔAUC −0.004 / 0.030 / 0.044 / 0.053, Brier skill −0.003 / 0.020 / 0.039 / 0.055.
- P0 run #1 (07:31:50Z) is recorded as `ERROR_SUPERSEDED` in `ATTEMPT_LEDGER.jsonl`; its evidence is preserved at
  `evidence/superseded/p0_blind_precheck_run1_ERROR_SUPERSEDED.json`. P0 run #2 is the binding P0.
- `C-07` (09:18Z, offline verifier/renderer only; zero impact on any P0/P1/P2 modeling script) `verify_pkg03.py` &
  `render_report.py`: added explicit `P1_STOP_NO_UNBLIND` cross-checks (`LEDGER_VS_P1_STOP_MISMATCH`, `T23_unblind_p2_despite_p1_fail`)
  and report wording after `EV10` cleanly stopped at `P1 CALIBRATION_FAIL` (`10/11 PASS`, `EV10_G1_P1_delta = 1552/2000`,
  mean ΔAUC `+0.013664` vs `0.015`, ZERO outer-fold Y unblinding). Also fixed `POST_2023_CONTRACT_RE` to `25..29`
  (since `2401/2405` are legitimate late-2023 dominant contracts filtered `< 1704067200` by pushdown) and closed
  tamper-test file handles via `with` (`-W error::ResourceWarning` safe).

- `C-08` (10:45Z, budget pruning helper only) `decide_sec10_3.py`: replaced placeholder 125 min SEC10_3 estimate
  with the empirically measured D1.2 §8.3 ×1.25 estimate `170.5 min` (measured EV10 11-env P1 `96.4 min` +
  3-arm IU P2 `~30 min` + 512-bar build/P0 `~10 min` = `136.4 min × 1.25 = 170.5 min`), which exceeds the
  remaining `163.12 min` under the `380 min` builder wall target (and protects the `>= 160 min` RedTeam reserve
  and Cloud Gemini quota). `SEC10_3` cleanly marked `DEFERRED_BUDGET` (`p = 1.0`, `m_U = 6` intact).
- `C-09` (10:46Z, offline verifier only) `verify_pkg03.py`: wrapped `render_all(b)` in `try/except` so malformed
  injected P2 files in `T23_unblind_p2_despite_p1_fail` are caught cleanly as structured verifier errors rather
  than raising `KeyError`.
