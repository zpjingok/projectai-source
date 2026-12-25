# Append-only operational clarifications

- 2026-12-13 Astra: near-zero abs(reference)<1e-3 values report absolute fp16 errors only; no absolute rejection threshold may be invented. RESEARCH_DRAFT.md did not set any near-zero absolute threshold and its hash remains unchanged. For other valid values report relative p99/max and fraction above .0005; do not invent an acceptance rate threshold.
- 2026-12-14 ZPJ-approved Batch 1 scale-up (operational orchestration binding, revision=0, no scientific protocol or hypothesis change; frozen first-arm and r3 files untouched):
  - `paired_session_kernel_r4.py`: `ee062dd63d78bca63170479fc2ae3316591a93aae72a5af53cc3a5662a1816d0`
  - `arm_worker_r4.py`: `8d92332ba24df7d1ca4193d4704a11b474afa7d05187d2f4525239b742d564dc`
  - `generate_paired_sessions_r4.py`: `e9597edae651aff812e860d86fa84c2a1f30ebd5d78d785528c6e0ad887bdeb0`
  - `audit_arm_r4.py`: `3221e624e3f0012ddb5ebf2650a6daf0f33bb25ed9236d1407b58f99f14e36da`
  - `verify_paired_local_r4.py`: `7b50a6371e51cb373580af605ab532ce78f129f330cb0d2298a6acb0843657ad`
  - Staged paired session scripts (`dataset_fingerprint=27e126ff...`, `rank_fingerprint=72173532...`):
    - session1 (`pjingz/batch1-r4-s1-m3s43-m0s17`): `f6697c9b9d15ae3a7a4607b64a7a3f2b9561263a1ad78aef27b05b076e455ccd`
    - session2 (`pjingz/batch1-r4-s2-m3s89-m0s43`): `9463267198d1490d8229b650b03a810f043f5b7efca5f307ddff55340b4b06d8`
    - session3 (`pjingz/batch1-r4-s3-m1s17-m0s89`): `480d05660ccb7a70b677a693f2fa258ec5fdc576890ce6240f7dc1970b6cc65d`
    - session4 (`pjingz/batch1-r4-s4-m1s43-m1s89`): `212cf6b6d596bc431558724f0d13089cbce5fcfab452765dcfbcf1a97db786f5`
