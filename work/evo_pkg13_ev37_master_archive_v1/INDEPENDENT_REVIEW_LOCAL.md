# Independent Local RedTeam Review — Container 5A / Package 13 (`EV37` Master Archive)

## 1. Verdict & Metadata

```text
Verdict                  = PASS_LOCAL_REDTEAM
Auditor                  = redteam-ev37 (fresh zero-history blank-context)
Model                    = gemini-4-neon-high
Authorization            = LC5-EVO-D1.2-CP5-CLOSURE-V1 + D-88
Container / Package      = Container 5A / Package 13 / EV37 Master Archive
Target Sandbox           = work/evo_pkg13_ev37_master_archive_v1
Reviewed Bundle          = work/evo_pkg13_ev37_master_archive_v1/EV37_REVIEW.zip
Bundle Size / SHA-256    = 308421 B / 5ba83dd1c31d74b3273f835723d7e1a1208b213c330740c9d182ffba514d57bf
Manifest SHA-256         = e9d0c46cdaa537393fc074b1a26ce8761b3a9e14ea2a46ddd3a587644a1d06a4 (outer == inner)
Prior Seal Path          = work/evo_pkg13_ev37_master_archive_v1/REDTEAM_PRIOR_SEAL.json
Prior Seal SHA-256       = 57dd852b2d8d9cef5c5518fd759d98b3434f0b7bbd601f527d512d1ce7c995c6
Review Completed UTC     = 2026-12-18T17:43:00Z
Verification Tier        = FULL_OFFLINE_REPLAY + LIVE_DISK_CRYPTOGRAPHIC_AUDIT
Promoted Winners         = 0 (0/6 m_U, 0/8 |D|, 0/12 m_action)
Next Authorization       = NEXT_NONE (pending Cloud Gemini CP-5 signoff & ZPJ decision)
```

## 2. Prior-Seal Discipline

- Before reading any file inside `work/evo_pkg13_ev37_master_archive_v1/`, `redteam-ev37` read only the read-only contracts (`handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md` §7 EV37 & §8, `handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md` §12.3) and sealed `work/evo_pkg13_ev37_master_archive_v1/REDTEAM_PRIOR_SEAL.json` with 7 adversarial counterexamples (`RT-EV37-CE-01`..`RT-EV37-CE-07`).
- Both `REDTEAM_PRIOR_SEAL.json` and this report comply strictly with `ADV-CP4-GEM-01` (zero host-absolute user/private paths; repo-relative paths only) and `ADV-CP4-GEM-02` (exact 64-hex SHA-256 digests).

## 3. Adversarial Counterexample Results (`7/7 PASS`)

| ID | Scope | Independent Result | Status |
|---|---|---|---|
| `RT-EV37-CE-01` | `core_v2.guards` live boundary attacks | Static `validate_input_path` blocked `12/12` forbidden tokens (`/a24/`, `a24_`, `/t5/`, `t5_`, `oot_2025`, `vault_2026`, `2024`, `2025`, `2026`, `test_core_v1.py`, `market-data/`, `.parquet`). Live `sys.addaudithook` blocked `16/16` `open()` attacks (`LockedDomainViolationError`), including `/tmp` symlinks to `e08_backtest/core_v1/sim.py`, `runs/evolution_ledger.jsonl`, and `AGENTS.md` resolved via `os.path.realpath`. Runtime `os.symlink` blocked (`LockedDomainViolationError`). Network lock blocked `4/4` (`socket.create_connection`, `socket.socket`, `urllib.request.urlopen`, `http.client.HTTPConnection` -> `NetworkLockError`). Shallow `/tmp/<flat>` failed closed: `src/build_ev37_archive.py` exited `1` (`Repo root not found at fixed depth; failing closed (ADV-CP2-GEM-01)`), and runtime guard blocked forbidden tokens, non-OS external paths, and read-only OS runtime writes. | `PASS` |
| `RT-EV37-CE-02` | `runs/evolution_ledger.jsonl` (`343` lines) & `evidence/full_trial_master_ledger.json` | Live disk `runs/evolution_ledger.jsonl` is `343` lines / `243412` B (`ba1f74b138713c7b535ff9ce1b4bd386674b9b9fc6ab7ab0ccdf37b33dfffd0b`). Exact byte-level prefix matches confirmed: `L1..319` = `212541` B (`3f95d236657a0a67...`), `L1..331` = `227694` B (`8df1cd39aeedb36a...`), `L1..341` = `241161` B (`a24e8d8de2aa13ce...`). Appended `L342` (`trial_id = 433`, `EV37_PRE_REGISTERED`) and `L343` (`trial_id = 434`, `EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW`) are schema-valid. Master ledger (`29` cards) has `promoted_winner_count = 0`, `all_cards_promoted_false = True`, Holm `n_rejected = 0` (`m_U = 6`, `|D| = 8`, `m_action = 12`). Exact statutory disposition codes verified for `EV20/32/22`, `EV31`, `EV33`, `EV34_EV35`, `EV36`, `SEC10_3`, `EV13`, and `SEC10_6_3_4` (all `outer_2020_2023_unblinded = False`, `slot_p_value = 1.0`). Cross-Route Zero-Contamination Preservation Clause verified `7/7` untouched (`W`, `H`, `R`, `A24`, `T5`, `OOT_2025`, `Vault_2026`; `contamination_count = 0`). | `PASS` |
| `RT-EV37-CE-03` | `evidence/exclusion_and_negative_heritage.json` live cross-check | All `6` statutory exclusion categories present; `zero_fake_zero_equity_filling = True`; `outer_evaluated_failed_cards_deleted_count = 0`. All `11/11` referenced `CP-3`/`CP-4` sealed evidence JSONs verified live on disk (`len(sha256) == 64`, `100%` SHA-256 match). Extracted quantitative negative heritage constants (`U20`, `EV10`, `EV11`, `EV12`, `EV14`, `EV16` incl. `1021 / 2447 = 0.417246`, `X20`, `EV21`) match sealed source JSONs. | `PASS` |
| `RT-EV37-CE-04` | Kahn DAG acyclicity + CLI queries + live disk SHA-256 & size of `snapshot_registry.json` | Independent Kahn sort on `evidence/dependency_dag.json`: `31` unique nodes, `82` edges, `0` dangling endpoints, `31/31` visited (`acyclic = True`). Live CLI `python3 -B src/query_archive.py --lineage EV37` exited `0` (`29` upstream nodes) and `--impact E01` exited `0` (`28` downstream nodes). Live disk verification of `evidence/snapshot_registry.json`: `30/30` official historical sandbox artifacts (`15` sandboxes x `review_zip` + `artifact_manifest`) passed `len(sha256) == 64`, exact disk SHA-256, and exact byte-size equality. The `2` self-referential fields under `current_5a_sandbox` explicitly use non-cyclic sentinels (`EXTERNAL_NON_CYCLIC_...`) to avoid a hash cycle. | `PASS` |
| `RT-EV37-CE-05` | `ADV-CP4-GEM-01` & `ADV-CP4-GEM-02` outer + zip full scan | `0` real host user/private path leaks across all outer files and all `46` zip members (only synthetic test fixture inside `tests/test_ev37.py` line 43 explicitly scoped to unit-testing the scanner). `0` truncated `sha256` fields across outer and zip JSONs. Outer `ARTIFACT_MANIFEST.json` equals inner `EV37_REVIEW.zip::ARTIFACT_MANIFEST.json` byte-for-byte (`e9d0c46cdaa537393fc074b1a26ce8761b3a9e14ea2a46ddd3a587644a1d06a4`). | `PASS` |
| `RT-EV37-CE-06` | Immutability & trace accounting | `e08_backtest/core_v1/FROZEN.sha256` verified `11/11` exact on disk. `real_market_parquet_opens = 0`, `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`. `stage_sum (171) == len(evidence/file_access_trace.jsonl) (171)` (`delta = 0`). Builder opens of `AGENTS.md = 0`. `git status --porcelain` confirms `0` edits to any historical sealed sandbox. | `PASS` |
| `RT-EV37-CE-07` | Deep semantic tamper attacks bypassing `ARTIFACT_MANIFEST.json` | All `7/7` semantic mutations (re-signing `ARTIFACT_MANIFEST.json` after each tamper) were caught fail-closed (`rc = 1`, `ok = False`) by `src/verify_ev37.py`: (1) delete `EV14` failure row -> `MASTER_LEDGER_MISSING_CARD:EV14`; (2) spoof `promoted_winner_count = 1` -> `PROMOTED_WINNER_COUNT_NONZERO`; (3) inject DAG cycle `EV37 -> E01` -> `DEPENDENCY_DAG_CYCLE_DETECTED`; (4) tamper historical zip SHA-256 -> `SNAPSHOT_VS_INPUT_MANIFEST_HASH_MISMATCH`; (5) inject host URI leak -> `ADV_CP4_GEM_01_HOST_PATH_LEAK`; (6) remove `BLOCKED_` prefix -> `ADV_CP2_GEM_02_BLOCKED_VIOLATION`; (7) drop `3` trace lines -> `TRACE_COUNT_VS_EXPOSURE_MISMATCH:168!=171`. | `PASS` |

## 4. Triple Clean `/tmp` + Shallow `/tmp/rt_ev37_flat` Offline Replay

- Runner: `/usr/bin/python3 -B -W error::ResourceWarning` (pure stdlib only).
- Environments: two nested clean unpack directories (`r1`, `r2`) and one shallow directory (`/tmp/rt_ev37_flat`).
- Commands executed identically in all 3 environments:
  - `unittest discover -s tests -v`: `rc = 0`, `0` warnings (`r1`, `r2`, `flat`)
  - `src/verify_ev37.py verify --bundle-dir .`: `rc = 0`, `0` warnings (`r1`, `r2`, `flat`)
  - `src/verify_ev37.py tamper-test --bundle-dir .`: `rc = 0`, `24/24` caught, `0` warnings (`r1`, `r2`, `flat`)
  - `src/render_report.py --bundle-dir . --check-only`: `rc = 0`, `0` warnings (`r1`, `r2`, `flat`)
- Determinism & purity: `unpack == r1 == r2 == flat` (`46/46` files 100% byte-identical); AST audit across `src/` (`18` files) and `tests/` (`2` files) returned `0` forbidden imports/calls; all `/tmp` replay directories cleaned after verification.

## 5. Minor Non-Blocking Observations

1. In `PROTOCOL.json`, `INPUT_MANIFEST.json`, `evidence/dependency_dag.json`, and `evidence/snapshot_registry.json`, legacy `E01`/`E02`/`E03` git commit references use 8-hex prefix `786d7f87` while `CP-1`..`CP-4` use 40-hex git SHAs. This affects only git commit metadata, not SHA-256 file hashes (which are `100%` 64-hex per `ADV-CP4-GEM-02`), and does not affect replay or tamper security.
2. All `core_v2.guards` protections and `verify_ev37.py` checks pass without defect; zero builder files or global ledgers were modified by `redteam-ev37`.

## 6. Budget Accounting

- RedTeam wall time: `~3.8 min` (cap `<= 7.0 min`), CPU: `< 0.01 core-h` (cap `<= 0.10 core-h`).
- Combined Container `5A` total: builder `11.5197 min` (`0.000065 core-h`) + RedTeam `~3.8 min` (`< 0.01 core-h`) = `~15.3 min` / `< 0.01 core-h`, strictly within `20.0 min / 0.25 core-h` Container `5A` budget cap.
