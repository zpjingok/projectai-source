# Ticket 1 tube_v3 local verification

Baseline implementation is 5e11ae0b. Current branch also contains the pre-existing 702b24d5 documentation update.

## Outcome

Each seed scans 15 domestic index series in 2023–2024 with include_contracts=False. All three produce zero candidates at gate 1 (score <= 0.43). No visual selection is available. Full funnels and empty candidate score lists are in results.json. Named frozen sample baselines remain unchanged from v2, with directed negative tests added across all five pairs.

## Metric and implementation decisions

- Six geometric segments follow the supplied v3 instruction, including near pocket positions, preceding peak positions, three-step slope displacement, outer line positions, independent candle envelope and far line spread/positions.
- Native same-hinge coordinates use exactly ATR14, with cross-hinge normalization sqrt(candidate_hinge / seed_hinge). Candidate hinge ratio is restricted to [0.5, 2].
- Score is max(weighted segment mean, 0.70 times the largest core position/envelope segment). CAP remains 0.38 and GRACE remains 0.05.
- The supplied P90-only three-step candle envelope still discards isolated spikes: three dilated high-envelope values are 3/50 = 6% of the residual pool. To satisfy the explicit 5 ATR spike rejection requirement, envelope segment 4 is max(P90 envelope residual, maximum envelope residual). This is an additional fixed protection, documented here for review.
- Free and directed roles must agree on the seed family at the scan gate. Inner veto checks extend through the nominated hinge.
- Three main modules are 130, 120 and 102 lines. Rendering and memory are extracted into two readable helper modules. No line minification is used.
- Feedback requires --review-id matching the PNG, seed and metric version. Memory rows and weight envelopes are versioned. Zero negative labels reset weights to ones.
- Review IDs bind seed profile, metric, used weights, scan fingerprint and signals. PNG, manifest and queue share the ID. Versioned signal IDs avoid reusing old UI labels. Immutable per-ID files are stored under runs/hinged_tube_reviews.
- Actual source contract IDs are preserved. Default index-only scanning avoids the previous index/contract display mismatch.
- Right-hand charts use the full sampled physical span, ending at the candidate bar. Candle envelopes are thin pale lines. Score and ma24_p90 are separate labels.
- Microsoft YaHei was unavailable at the checked path, so local PNGs use Arial Unicode.

## Validation

Final test output is in tests.log and regression.log. The first regression attempt failed solely because local NOW.md exceeded 6144 bytes. Header and this task's entry were compacted while preserving the unrelated local task entry, then the suite was rerun. The first attempt is retained as regression_first_attempt.log.

Named sample individual-research cutoffs and purposes are unchanged from handoff/ticket1_20261212_v2. No batch scan includes 2025/2026 data. Date strings in funnels encode Shanghai wall time using the owning cache convention, despite their serialized +00:00 suffix.

This is a shape-retrieval experiment. No profitability evaluation or WRC/SPA test was run. The zero-candidate result does not establish whether the remaining limitation is scarcity, metric strictness or residual feature mismatch.
