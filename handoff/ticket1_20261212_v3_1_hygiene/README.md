# Ticket1 feedback and sampling hygiene

## Accepted human feedback

ZPJ explicitly labeled S-0374 chart 1 from review 2a150019f2f9 as LIKE. Exactly one corresponding record was appended using the actual current CLI before the geometry edit. accepted_feedback.json is a preserved copy. Equal weights were retained by the concurrently developed learning gate. No synthetic LIKE or DISLIKE was added.

The hygiene export refers to the same candidate ID and underlying bar, with a new review ID and recomputed coordinates. accepted_feedback_coordinate_projection.json links the original human label to the revised coordinates without inventing a second human judgment or modifying the original ledger row.

## Changes

For hinge >20, candle high/low samples use the complete causal integer interval between grid steps. Moving-average interpolation remains unchanged. Under a short direction the directed upper/lower envelope still flips correctly.

Three-step excursion support now pads two zero values before dilation. This makes an isolated near-window spike occupy exactly three cells in the 54-cell pool at every position. METRIC_VERSION remains tube_v3_1. Thresholds remain unchanged.

Tests add raw-OHLC spike injection for hinge 35/60 at lags 0..6, both directions, equal-amplitude translation invariance, and a full scan without geometry or role mocks. The full-scan fixture is the repository's pre-2025 S-0842 series, while production and forensics remain domestic index-only.

## Parallel workspace changes and verification boundary

At task start the working tree already had concurrent feedback-bridge changes to seed_fast_query.py, hinged_tube_memory.py, hinged_tube_render.py and hinged_tube_review.py. They introduce a 30-wave learning gate and a post-2024 seed-render prohibition. They have been preserved, without reversal or inclusion in this geometry patch. Concurrent changes are captured in concurrent_changes_before.patch.

verify_isolated.py loads those owning modules from the fixed 0a216b76 commit into memory while using the live hygiene geometry and test file. It does not write the baseline modules onto disk. This distinguishes our regression from ongoing integration work. The four owning source files have identical start/end SHA256 values during this task.

The frozen-baseline run passes all 20 geometry/review tests and the 58-test existing suite (57 passed, one skipped). The live workspace run is recorded separately. It has two failures from changed learning-policy expectations and two errors from the new post-2024 renderer gate. These are not reported as a green current-workspace result.

## Read-only near-miss diagnostics

near_miss_forensics.json records five confirmed diagnostic waves per seed. It first exhausts role-passing observations with MA24 P90 <=0.45, then uses the lowest-MA24 fallback observations only if five waves are unavailable. Every fallback is explicitly marked. The 0.45 threshold is diagnostic only and is never applied to the production queue.

The +/-2 phase cases are separate completed decision anchors. Each uses only history up to its own close. Positive offsets are not backdated to the original decision, used to choose the original candidate, or included in its chart. No return or trade result is read.

- S-0833: 5 waves, 5 within diagnostic 0.45; minimum MA24 0.300725, minimum score 0.385577; qualifying phase cases 0.
- S-0839: 5 waves, 1 within diagnostic 0.45; minimum MA24 0.425271, minimum score 0.454886; qualifying phase cases 0.


S-0833 has cases with matching near MA geometry but larger preceding-peak and far-base deviations. The closest score is just above the fixed cap. S-0839's lowest role-passing MA24 already exceeds the strict geometry cap. None of the nominated +/-2 cases passes all gates. These observations do not establish intrinsic market rarity.

## Reproduction

    PYTHONPATH="$PWD" .venv/bin/python handoff/ticket1_20261212_v3_1_hygiene/verify_isolated.py tests quant_lib.self_learner.phase3_atlas.tests.test_hinged_role_tube -v
    PYTHONPATH="$PWD" .venv/bin/python handoff/ticket1_20261212_v3_1_hygiene/verify_isolated.py tests quant_lib.self_learner.phase3_atlas.tests.test_sop_v31_evolution
    PYTHONPATH="$PWD" .venv/bin/python handoff/ticket1_20261212_v3_1_hygiene/verify_isolated.py forensics

The approved original review remains archived. A compatibility projection is provided for later integration with the parallel feedback bridge. This task's geometry and tests are also preserved as a patch against the fixed review commit. No unrelated local work is part of that patch.

The live existing 58-test suite also passes (57 passed, one skipped). The live 20-test hygiene/review suite remains at 16 passed, two failures and two errors because of the concurrent policies.
