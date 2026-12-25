# E00 Single-Order Authorization Record (Sanitized)

- **Work Order**: `E00` / `WO-00 Rev.2` (Synthetic Engineering, Public Contracts, and Control-N3_v3 Wiring Verification)
- **Active Design**: `LC5-RC2` (`handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md`, SHA-256 `d550ceddf4dfe9e66d6812708dd8f359fbe2f1856a2d50b295f58e55c3a8c9bf`)
- **Supersedes for E00**: `BLUEPRINT.md` (RC1 historical draft; NOT used as active spec). Replaces legacy WO-00 Muse review prerequisite with ZPJ-designated Gemini independent review per `BLUEPRINT_RC2.md` §1.2.
- **Issuer**: ZPJ
- **Issued Date**: 2026-12-16
- **Executor**: Antigravity (local CPU, single-order execution only)
- **Independent Reviewer**: Gemini (not involved in E00 implementation)
- **Code Baseline**: branch `codex/stop-r2p1-closure-archive`, commit `3d64a8eccf6dbdfad169c245aec92fabe2cb5b93` (parent `8983e66804bfe083ad38f98d60de79ad008f97c5`)
- **Ledger Read-Only Prefix**: `runs/evolution_ledger.jsonl` lines 1–317, max `trial_id` 408, SHA-256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`

## Authorized Scope
- Sole writable directory: `work/dual_route_sandbox_v1/`
- Domain: `S` (in-memory deterministic synthetic data only)
- Compute: local CPU only, Tier S budget (total cap 60 min wall / 2 cores / 2 CPU core-hours; builder cap 48 min wall / 1.6 CPU core-hours; ≥12 min and ≥0.4 CPU core-hours reserved for independent replay)
- Deliverables: 8 independently importable components, 14 positive/negative acceptance fixtures (01–14), 8 synthetic scenarios × 5 reps = 40 unique engineering wiring drills (`E00_SMOKE`), independent mathematical verification of Wilson 95% bounds & cost-aware physical first-passage boundaries, tamper-detection verification, and portable sanitized `E00_REVIEW.zip`.

## Explicit Prohibitions
- No reading of real market data, NPZ/Parquet caches, real cards, historical predictions, or model weights.
- No importing of production modules (`quant_lib`, `e08_backtest`, `live_monitor`).
- No GPU, network access, package installation, cloud upload, or paid service calls.
- No modification of frozen source code, core_v1, global ledger, lock files, protected docs, or git/system config.
- No `git commit`, `git push`, or deployment.
- No formal `N=2000` or diagnostic `N=200` statistical calibration runs, and no 20,000-rep bootstrap.
- No starting `E01` or any downstream work order.
- Maximum allowed verdict: `INTERFACE_PASS` / `CALIBRATION_NOT_RUN` / `PENDING_INDEPENDENT_REVIEW`.
- Immediate halt upon delivery pending Gemini independent acceptance.
