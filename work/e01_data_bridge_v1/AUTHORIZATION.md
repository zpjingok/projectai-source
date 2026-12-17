# E01 Step 1 Single-Phase Authorization Record (Sanitized)

- **Work Order**: `E01` (Missing Path Extraction & Shared Data Reconciliation) — **STEP 1 ONLY (`[x] Step 1 / [ ] Step 2 / [ ] Step 3`)**
- **Active Design**: `LC5-RC2` (`handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2.md`, verified unchanged on E01 in `BLUEPRINT_RC2_1.md`)
- **Work Order Spec**: `handoff/lifecycle_to_batch5_20261216/E01_ANTIGRAVITY.md` (SHA-256 `6456f73c79dd93e77ebccb4a02fe523f40e961ea8604473b9a3a8a0f6a2812dd`), approved by Gemini (`APPROVE_E01_DRAFT_FOR_STEP1`, commit `141efba1`)
- **Issuer**: ZPJ (`2026-12-16`)
- **Executor**: Antigravity (local CPU, Tier M cap, single-phase Step 1 only)
- **Independent Reviewer**: Gemini
- **Sole Writable Directory**: `work/e01_data_bridge_v1/`

## Step 1 Strict Boundaries
- **ZERO OHLC payload rows materialized**, **ZERO 2024+ row payloads deserialized**, **ZERO bytes read from `I_* / M_*` NPZ members**.
- Permitted read-only operations:
  1. Directory/path inventory & Parquet footer metadata (`ParquetFile.schema_arrow` + `ParquetFile.metadata` row-group statistics) for D-domain 10-symbol whitelisted sources and `runs/wo_inc01_20261215/local_cache/*.parquet` ONLY.
  2. ZIP central directory & `.npy` header-only (`numpy.lib.format.read_array_header_*`) inspection on `runs/wo_inc01_20261215/local_cache/*.npz` (`I_*/M_*` members NEVER opened or read).
  3. Static AST/text read-only domain-dependency audit of `e08_backtest/core_v1/` and `e08_backtest/core_v1/tests/` (and referenced legacy parity Python source files).
  4. Unit tests on pure synthetic/in-memory fixtures for `OBS-01` rational boundary checks, `OBS-02` cross-arch tolerance comparison, 5-sentinel pre-load rejection guards, and zero-`I/M`-read `.npz` header inspection.
- **Explicitly Forbidden**:
  - Entering Step 2 or Step 3; reading any real OHLC bars, subbars, 2024/2025/2026 rows, T5 symbols, `SHFE.au/ag`, `I_*/M_*` arrays, or real chart cards; executing `core_v1` tests against locked domains; modifying `work/dual_route_sandbox_v1/`, `quant_lib/`, `e08_backtest/`, `runs/evolution_ledger.jsonl`, or baseline branch `3d64a8ec`.
- **Halt immediately after Step 1 delivery pending Gemini independent review & ZPJ Step 2 authorization.**
