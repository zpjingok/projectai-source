"""Batch 1.5r2 (kaggle_batch15_r2_20261215): Zero-GPU Branch 0 Repair, Boundary Purification, and Clean-Export Verification.

Read-only discipline:
- NEVER modifies foundation_v2/r3/r4, batch1, batch15, runs/kaggle_batch15_20261214, or handoff/kaggle_batch15_20261214.
- GPU budget is strictly 0.0000h (CUDA_VISIBLE_DEVICES="", torch.set_num_threads(2)).
- Appends only to runs/evolution_ledger.jsonl via locked dynamic max(trial_id)+1 allocation.
"""
from __future__ import annotations

PROTOCOL_ID = "kaggle_batch15_r2_20261215"
PARENT_PROTOCOL_ID = "kaggle_batch15_20261214"
PARENT_COMMIT_SHA = "d114684a5d9d1b37af34e7baf4e4da494995f02d"
BATCH1_LEGAL_VERDICT_IMMUTABLE = "INSUFFICIENT_EVIDENCE_STOP"
