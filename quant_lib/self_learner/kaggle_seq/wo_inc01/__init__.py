"""WO-INC-01 (wo_inc01_20261215): Zero-GPU Incremental Trading Information Acceptance Test.

Strictly read-only with respect to foundation_v2/r3/r4, batch1, batch15, and batch15_r2.
Zero GPU usage (0.0000h), zero encoder weight retraining, zero 2025/2026 or 5-transfer-symbol access.
"""

PROTOCOL_ID = "wo_inc01_20261215"
PARENT_PROTOCOL_ID = "kaggle_batch15_r2_20261215"
PARENT_COMMIT_SHA = "d624b6643d30f7b6a22ec5c567630c4bca60b003"
WORK_ORDER_A_CODE_COMMIT_SHA = "c174336be40c3b4fe2001ba34bcc22d51aa6c0a3"
BATCH1_LEGAL_VERDICT_IMMUTABLE = "INSUFFICIENT_EVIDENCE_STOP"
BATCH15_R2_LEGAL_VERDICT_IMMUTABLE = "STOP_TEST_INVALID"
