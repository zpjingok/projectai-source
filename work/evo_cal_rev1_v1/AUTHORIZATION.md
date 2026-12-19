# LC5-EVO-D1.2.1 / CAL-REV1 — Local Pre-Run Authorization Record (LOCAL_ONLY)

- **Work Order ID**: `CAL-REV1` (Synthetic Statistical Calibrator Remediation)
- **Authorizer & Basis**: Single-card written authorization from ZPJ under `LC5-EVO-D1.2.1`, with explicit parent re-anchor disclosure (`actual_parent_commit` on top of `historical_baseline_commit`).
- **Branch**: `codex/stop-r2p1-closure-archive`
- **Historical Baseline Commit**: `8d65cf6abfd56ed9935862685aeca8825870b1b9` (anchor for father contract citations `RC2.1`, `D1.2 §3, §8.1-8.3, §10`, `Rev1.1`, and `CP-5`).
- **Actual Parent Commit**: `59d6080ad8502ceb11b5fd4275b9fb189b57a737` (32-file governance, `research_audit/`, and `D1.2.1` contract sync commit directly on top of `8d65cf6a`; `0` touches to historical scientific packages, `runs/evolution_ledger.jsonl`, or `e08_backtest/core_v1/`).
- **Dual Frozen Contracts (verified raw UTF-8 SHA-256)**:
  - `handoff/lifecycle_to_batch5_20261216/D1_2_1_CLOSE.md`: `1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775` (`9,135` bytes)
  - `handoff/lifecycle_to_batch5_20261216/D1_2_1_ANTIGRAVITY.md`: `7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7` (`29,083` bytes)
- **CP-5 Signoff Reference (reference string only in public files)**:
  - `handoff/lifecycle_to_batch5_20261216/CP5_GEMINI_REVISION_REVIEW.md` §D (`NO_CANDIDATE / RESEARCH_ONLY`, `CP-5 @ 8d65cf6abfd56ed9935862685aeca8825870b1b9`)
- **Input Whitelist**:
  - Frozen dual contracts above (byte-identical copies in `work/evo_cal_rev1_v1/contract/`).
  - Static text-only historical references (NEVER import, execute, modify, or rerun):
    1. `work/evo_pkg03_ev10_11_12_v1/src/pkg03_p1_engine.py` (`916730cbf4f8363f20fc628d2fc59533e10b1b7441adc0ab3947421f5766aa24`)
    2. `work/evo_pkg04_ev16_shock_v1/src/ev16_p1_engine.py` (`285f5e31c76d024a4779fa48bf4cb6a4f8465e00e67bbd80aed2048a020fd2b4`)
    3. `work/evo_pkg05_ev14_ev13_v1/src/ev14_p1_engine.py` (`033d13450307c27a8743a38932d82a8b82f159f0e87fcd0f84d6374ef7d2c088`)
  - Static hash-check-only protected locks:
    - `e08_backtest/core_v1/FROZEN.sha256` (`11/11 OK`, NEVER run `test_core_v1.py`).
    - `runs/evolution_ledger.jsonl` (`345` lines, `245,951` bytes, `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91`, ZERO edits/appends).
  - Strictly forbidden: real `.parquet` files, real feature matrices, `strategy-research-v2/`, `A24/T5/OOT/Vault`, external network, GPU, third-party Python packages (`numpy`/`scipy`/`pandas`).
- **Exclusive Write Directory**: `work/evo_cal_rev1_v1/` (`contract/`, `src/`, `tests/`, `evidence/`, `private_local/`, `tmp/`). All `TMPDIR`, caches, and clean replay dirs remain strictly inside `work/evo_cal_rev1_v1/tmp/`.
- **Budget**: `<= 2 CPU`, `<= 4 GiB RAM`, `<= 2 GiB tmp`, `<= 0.25 GiB retained`, `GPU = 0`; total cap `60 min` wall / `2.0 core-h`, `builder-cal` net cap `<= 45 min` wall / `<= 1.50 core-h` (reserve `>= 20%` for independent RedTeam).
- **Validity**: Single-card run valid until first delivery or stop.
- **Review Split (D-88 Dual-Isolation)**: `builder-cal` implements, runs local tests, packages sanitized `CAL-REV1_REVIEW.zip`, and performs self-replay; independent `reviewer-redteam-cal` seals prior counterexamples before opening deliverables and produces `REDTEAM_PRIOR_SEAL.json`, `INDEPENDENT_REVIEW_LOCAL.md`, `DELIVERY.json`.
- **Publish Authority**: `builder-cal` executes `0` git commits/pushes; coordinator handles precise staging and publishing only after local RedTeam and sanitization pass.
- **Scientific Votes**: `0`.
- **Stop Point**: `NEXT_NONE` (no automatic launch of `W20` or any other card).
