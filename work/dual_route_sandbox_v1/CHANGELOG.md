# E00 Engineering Changelog

## 2026-12-16 · v1.0-protocol-lock
- Locked `PROTOCOL.json`, `AUTHORIZATION.md`, `INPUT_MANIFEST.json`, `EXPOSURE.json`, and `PROTECTED_BEFORE.json` before code execution.
- Verified code baseline `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93` (`codex/stop-r2p1-closure-archive`), `runs/evolution_ledger.jsonl` prefix 317 (`ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`), and all 7 `RC2_MANIFEST.json` document SHA-256 digests.
- Chose zero-dependency Python >= 3.9 stdlib implementation for all 8 components so independent replay is bit-for-bit deterministic across platforms and Python environments without package installs, BLAS nondeterminism, or external caches.
- Note on pre-existing working tree state: preserved untouched pre-existing uncommitted documentation files (`NOW.md`, `handoff/README.md`, `handoff/archive/20261216-0147_lifecycle_review/`, `handoff/lifecycle_to_batch5_20261216/`, `shotcut/conversations/2026-12-16_*.md`).

## 2026-12-16 · v1.1-p1-v3b-baseline-prob-fix
- **Bug caught during self-audit of ATT_04**: In `synthetic_data.py` / `cli.py` / `fixtures_14.py`, `P1` passed `p_true_map` (which included the injected shape signal `beta_shape * s0`) into `run_v3b_conditional_null` instead of baseline-only `p_base(B)`, causing `P1`'s `v3B` conditional null `mean_delta_auc` to stay high (`+0.0970`) instead of collapsing near zero under baseline-only null.
- **Fix**: Split `p_base_map` (baseline `B` only, zero candidate signal) from `p_true_map` in `src/synthetic_data.py`, wired `p_base_map` into `run_v3b_conditional_null` across `cli.py` and `fixtures_14.py`, and strengthened Fixture 14 assertion to require `real_delta_auc - v3b_null_delta_auc > 0.05`.
- **Budget rollup**: Updated final `BUDGET.json` / `REPORT.md` to report both single-run replay cost and cumulative builder cost summed across all entries in `ATTEMPT_LEDGER.jsonl` (including ATT_01..ATT_04 prior to the fix).
- **Seal-order audit (`ATT_07`)**: Standalone `verify.py` immediately caught a SHA-256 mismatch on `ATTEMPT_LEDGER.jsonl` because the test harness appended `ATT_06` after `ATT_06` sealed `ARTIFACT_MANIFEST.json`. Final seal now freezes `ATTEMPT_LEDGER.jsonl`, reconciles `PROTECTED_AFTER.json` / `PROTECTED_RECONCILE.json`, updates final `BUDGET.json` & `REPORT.md`, and writes `ARTIFACT_MANIFEST.json` as the strictly final mutation before zipping `E00_REVIEW.zip`.


