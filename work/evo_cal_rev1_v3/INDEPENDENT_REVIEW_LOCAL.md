# CAL-REV1-R2 · PASS_LOCAL_REDTEAM · NEXT_NONE

Local synthetic engineering review only. Real Linux /tmp dual extraction remains UNVERIFIED_LOCALLY. No scientific vote or subsequent card.

## Independence and anchors

Fresh reviewer, no Builder transcript, source or evaluation supplied. The written order was visible including its construction requirements. Prior seal created before the first v3 file read at 2026-12-19T09:19:56.883464+00:00. Its SHA-256 remained 5b122456e7af26a090393bb9a11ce38f5d135b3d1d02a3b0d839464d0e7e6216 at review close. Checks completed at 2026-12-19T09:23:08.936057+00:00.

ZPJ authorized transfer from Antigravity after quota exhaustion to Codex + Subagents, with separate Builder and independent Redteam. ZPJ written re-anchor from 6a360726b33ec302f9646d757896b2e456adfd81 to 975a8e4cc8a382df83ee61e8c43d25fc6a30cac7 covers 175 additions only (62 v1 local files, 112 v2 local files, one handoff document). No edits to original public files or frozen assets.

HEAD and the local origin tracking reference agreed before and after replay. Remote refresh and staging remain with the orchestrator. The protected path status was clean. Frozen core static checks passed 11/11. The ledger had 345 lines with SHA-256 00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91. The contract copies and originals matched both written digests. No core tests, historical programs or real market reads.

## Independent archive checks

18 unique ordinary ZIP members matched external bytes. The 17 non-manifest files matched inventory lengths and hashes. Checked path containment, traversal, duplicate and symlink exclusion. Python 3.9.6 AST imports checked against an explicit standard library and local module allowlist. Regex checks of public bytes for home paths, real archive paths and private key headers found no leaks. Synthetic path guard literals are expected.

## Dual offline replay

Fresh local directories tmp/rt_replay_1 and tmp/rt_replay_2. TMPDIR scoped to this card. No host temporary directory used for extraction or fixtures.

| Command | First | Second |
|---|---|---|
| python3 -I -B verify.py --public | rc 0, ok true | rc 0, ok true |
| python3 -I -B verify.py --tamper-test | rc 0, 9/9 | rc 0, 9/9 |
| python3 -I -B -m unittest discover -s tests -v | rc 0, 14 OK | rc 0, 14 OK |

Public and tamper outputs each matched byte for byte across directories. Rehashed attacks and their first rejection reasons follow.

- A1_summary_count_tamper_with_rehash_and_rerender — Semantic mismatch: evidence/summary.json counterexamples != offline recomputation
- A2_audit_subtotal_tamper_with_rehash — Audit access_summary mutually exclusive subtotal conservation failed
- A3_report_md_drift_with_rehash — REPORT.md byte-exact rerender mismatch
- A4_host_path_sanitization_with_rehash — SCOPE.json: forbidden pattern 'host_users_path'
- A5_frozen_contract_tamper_with_rehash — contract/D1_2_1_CLOSE.md SHA-256 mismatch
- A6_float_tamper_2e12_with_rehash_and_rerender — Semantic mismatch: evidence/summary.json counterexamples != offline recomputation
- A7_4way_manifest_sha256_tamper_with_rehash — Semantic mismatch on calibration_receipt
- A8_non_stdlib_ast_whitelist_with_rehash — src/pack_public.py: non-whitelisted import 'yaml'
- A9_receipt_sha256_with_rehash — Semantic mismatch on calibration_receipt

## Independent adversarial probes

- CLOUD-01. Nested semantic comparison accepted the adjacent means and rejected a large perturbation, 103 versus 104 and True versus 1. Checked both Wilson gate classifications for every k in 0..2000 and interval agreement with the verifier within 1e-12. Both gates rejected 1999 rounds. Null boundaries 126/127 and 173/174, power boundaries 1564/1565 and 1635/1636 matched the contract.
- CLOUD-02. Non-disk checks under /tmp/sim_repo and /private/tmp/sim_repo allowed a sandbox write classification, rejected forbidden data, ledger writes and traversal with their specific codes, and returned HOST_TMP_BLOCKED for unrelated temporary writes.
- CLOUD-03. Independent ready/go barrier on two isolated worker processes with different seeds and parameters but one approved slot. Results in launch order followed by a changed-input restart (status and draws) were [['FORMAL_LOCK_RERUN_BLOCKED', 0], ['OK', 2000], ['FORMAL_LOCK_RERUN_BLOCKED', 0]]. No loser or restart sampled.
- CODEX-04. In a separate local synthetic store, changing the expected manifest, slot lock input, input lock identity or receipt returned EXTERNAL_MANIFEST_SHA256_MISMATCH, SLOT_LOCK_IDENTITY_MISMATCH, INPUT_LOCK_IDENTITY_MISMATCH or RECEIPT_SHA256_MISMATCH respectively. Restoring the originals allowed replay. All replay outcomes recorded zero draws.
- CLOUD-05. Used a separately implemented recursive reference encoder on the full MAIN_NULL_N0 body and checked an actual fresh receipt. Raw mean 6.409376234207663e-05 remained a number. Replacing the nested mean with math.nextafter toward zero (6.409376234207662e-05) preserved digest b4039b6ca7c08ff2725b66b4b67faf4d094624ab846d88582e68eb13a523bed6 and replay success. Unsigned increments of 1e-11 and 1e-9 independently returned RECEIPT_SHA256_MISMATCH with zero draws. Changing count, flag to integer, verdict, slot key, manifest or input digest also failed without draws.
- Signed zero and both signs of 1e-16 produced the same 0.000000000000 text and digest. NaN and both infinities raised ValueError. Unknown objects and non-string dictionary keys raised TypeError. True and 1 hashed differently. Fixed decimal rounding only promises stability inside a rounding bucket. Adjacent floats across a rounding boundary can still differ.

## Packaged cases and local evidence

These are the package fixtures rerun in both clean directories. The additional probes above used separate reviewer inputs.

- CE-01 PASS — Exact N=2,000 Wilson 95% 8 boundary counts + missing/extra rounds INVALID
- CE-02 PASS — Cross-stage seed collision and historical formal seed reuse blocked
- CE-03 PASS — Persistent formal lock blocks same-process and post-restart reruns; 4-way read-only replay passes
- CE-04 PASS — Retains best earlier iteration when final iteration is worse + earliest tie-break
- CE-05 PASS — Upper-bound 0.92 unreachable HOLD + 4096 precision exhaustion HOLD + budget exhaustion HOLD
- CE-06 PASS — Formal drift HOLD for low (0.013664/0.015) and high (1.035); drift NEVER masks null 174/2000 FAIL
- CE-07 PASS — Fixed 2.5:1 ratio bivariate and separate marginal-only pair -> HOLD_JOINT_UNVERIFIED
- CE-08 PASS — Invertible coherent 2-parameter bivariate fixture attains simultaneous joint PASS
- CE-09 PASS — Exact injection r=1.000 with low power 1,552/2,000 -> strict FAIL
- CE-10 PASS — Cross-platform recursive semantic_equal comparator (6 mandatory cases) (6/6)
- CE-11 PASS — /tmp & /private/tmp sentinel priority non-disk fixtures + traversal/symlink guards (9/9)
- CE-12 PASS — AuthorizedFormalRunManifest + atomic (card_id, env_id) Slot Lock (8 mandatory blocked scenarios)
- CE-13 PASS — 4-way identity binding in read-only verify_formal_replay (7 mandatory negative tests) (7/7)
- CE-14 PASS — Canonical receipt hash, exact types, finite floats and zero-draw rejection (16/16)

Recomputed all 11 input and private file commitments. Matched 658 local trace events to category and phase counts. Compared private counterexamples, formal counts, verdicts and receipt hashes to public summaries. Private local evidence stays outside the archive. Builder resource history and system-wide filesystem activity were not independently instrumented. Actual Linux /tmp replay awaits cloud review.
