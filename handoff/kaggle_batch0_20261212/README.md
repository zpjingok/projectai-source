> 本轮原始施工记录保留；后续四项收尾已完成，当前入口为 [Batch 0 收尾 v2](../kaggle_batch0_finish_v2/README.md)。旧相位包与行遮盖不再作为当前训练候选。

# Batch 0 local implementation

Scope: local data prerequisite audit, ten-timeframe Parquet package, causal feature/TCN skeleton, CPU smoke. No upload, production integration, trading backtest, or OOT access.

Specification: `quant_lib/self_learner/Kaggle/batch0-handoff-v2-2026-12-13.md` (user-authorized). Execution date: 2026-12-12 America/Los_Angeles; source document date retained.

## Reproduction

Run from repository root with `.venv/bin/python`, `PYTHONDONTWRITEBYTECODE=1` and project-local TMPDIR.

- `-m quant_lib.self_learner.kaggle_seq.pack --out runs/kaggle_batch0_20261212/package`
- `-m unittest quant_lib.self_learner.kaggle_seq.test_batch0`
- `-m quant_lib.self_learner.kaggle_seq.train --package runs/kaggle_batch0_20261212/package --out runs/kaggle_batch0_20261212/smoke`

## Protocol and acceptance

- OHLC-derived inputs only; MA pool includes MA50 independently; all missing history is masked.
- MA features are causal precomputed history (up to 600 bars), separate from six direct sequence lengths. TCN receptive field is 511 bars, capped by actual input length.
- Mean-pool original/mirrored encoder projections; mirrored OHLC swaps upper/lower wicks. Retrieval embeddings obey mirror invariance by construction. Reconstruction transforms back to the original orientation.
- Whole-row masking removes every derived channel of a hidden row. Other historical rows remain causal. This prevents direct same-row leakage; neighboring rows can still constrain price and MA values. Stronger derived-dependency masking is pending before Batch 1.
- Data uses Shanghai wall-clock epoch encoding, **not UTC**. Cutoff is strictly before 2025-01-01 wall-clock. Prefix rows before 2016 are warmup only.
- 2d/4d: non-overlapping complete daily groups anchored at first available daily prefix row. This is an explicit separate phase, **not verified equivalent to Workbench** (calendar/anchor-based). No sample-count multiplication.
- Subbar counts measure contained rows only. They do not prove completeness or executable touch order. Exact barrier arbitration remains local and is not implemented by these summary columns.
- Package is a local research index-contract dataset, not tradable-main-contract validation and not an approved cloud upload payload.
- Smoke cutoff <=2021; 2022/2023 evaluation and 2024 final evaluation are not run. CPU speed cannot estimate T4 GPU memory reliably.
- No trading hypothesis is evaluated. Loss decrease and clusters are engineering checks only.

Raw daily timestamp audit is implemented in `audit.py`; available sources contain no pre-2016 daily prefix. Historical completeness is not certified.

See `PROTOCOL.md` for event schema, freedom ledger, and deferred validation gates.

## Outputs and status

Machine results: `runs/kaggle_batch0_20261212/package/manifest.json`, smoke `smoke.json`, test logs and report. These are local outputs, excluded from Git. No raw dataset or training tensors may be pushed.

Open Batch 1 gates: Workbench phase parity, strict masking-dependency policy, GPU throughput/memory, exact barrier replay, event-risk-set schema and nested fold implementation. Batch 0 must not be represented as approval for Batch 1.
