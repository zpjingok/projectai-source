# Ticket 1 tube_v3_1 controlled comparison

## Outcome

The final default index-only export has one S-0374 candidate and no S-0833 or S-0839 candidates. The full universe adds no confirmed wave. Default include_contracts=False is retained. This result describes retrieval under this metric and cutoff, without establishing intrinsic market rarity.

## Source review correction

The pasted cloud report's baseline summary is inconsistent with the pinned repository. S-0839 is FAMILY_ARC_TURN at 300 minutes, S-0374 is FAMILY_TREND_MULTI_RAIL at 600 minutes, and the negative cards are 3m. FAMILY_BOTTOM_ARC_LAUNCH and FAMILY_TOP_ROLLOVER do not exist in the pinned plugin. Actual baseline output is preserved in baselines_before.log and baselines.log. The report's v2 counts also conflict with the prior committed raw logs. We used actual code and local bars for the comparison.

## Reproduction and controlled variables

Run from the repository root:

    PYTHONPATH="$PWD" .venv/bin/python handoff/ticket1_20261212_v3_1/run_ablation.py

The diagnostic pins role logic and baseline scores to 1ae0db12 through git show. All metrics share the same series, warmup, adjacent hinge ratios, free/directed family check, Fb3 gate and natural-wave confirmation. Every strict count includes the true MA24 P90 <= 0.38 condition. The 15 index entries are a subset of the same 204-entry table. No profitability evaluation is performed. Market bars are limited to 2023–2024, with the existing named frozen seed templates used for individual shape research.

M0 is the pinned symmetric maximum envelope. M1 removes only its maximum override. M2 changes the envelope and far spread together, with the requested true MA24 quality gate. M2 is a combined correction, so the six cells cannot separately attribute its effect to envelope versus far spread.

## Endpoint correction and full attempt history

The supplied raw excursion pseudo-code omits the three-step dilation described in its text. We first dilate per-step own-MA upper/lower excursions with a three-step trailing window, then compare candidate excess over the seed.

The unextended 50-value P95 pool catches an interior single spike but misses spikes at the final two steps, where the decision cutoff censors their three-step support. edge_spike_diagnostic.json records the failure. A temporary endpoint-maximum guard fixed those synthetic failures but changed the S-0374 candidate score from 0.347732 to 0.425641, so it was rejected as a replacement for the requested percentile behavior. Its full experiment is retained in ablation_6grid_edge_max.json and ablation_edge_max.log.

The final metric completes support by appending the last already-observed excursion value twice per side before taking P95. This yields a 54-value pool, with three support values representing 5.56% of it. It uses no future bar and no new adjustable threshold. It is an explicit endpoint continuation assumption beyond the supplied 50-value formula. The independent tests inject a 5 ATR upper or lower spike at every near-window position, including the cutoff, and verify rejection. A smoother candidate against a seed with a 1.8 ATR wick incurs no reverse penalty.

The initial proposed-formula experiment is preserved in ablation_6grid_initial.json and ablation_initial.log. The final requested 2x3 table is ablation_6grid.json. No unsuccessful trial is hidden.

## Engineering and verification

Strict and grace candidates both require true_ma24_p90 <= CAP, so geometric failure cannot keep a wave alive through grace. Memory rejects repeated feedback for the same metric/review/seed under the ledger lock. A correction must use a new review. The empty chart draws only the seed color. The end-to-end scan test uses a repository-frozen pre-2025 series from S-0842 for its bar clock, mocked geometry to isolate the hard MA24 gate, and the actual natural-wave settlement function.

The first new test run used S-0839 as that fixture and failed because its frozen cache had no 2023–2024 bars. The failed output is retained in tests_first_attempt.log. We corrected the fixture without modifying production gates.

NOW.md exceeded the size budget because of concurrent unrelated task notes. The unchanged historical Run 284/285 paragraph was retained in now_historical_baseline.md and replaced with its report links. Other task notes were preserved locally.

All five plugin/helper modules remain <=150 lines. Four owning base files have zero diff. Output PNG text uses Arial Unicode because Microsoft YaHei was unavailable in the checked font location. Review IDs bind PNG, queue, seed and metric. Candidate data ends at t*. Existing named-template cutoffs are unchanged from the prior handoff.

## Full six-grid results

| Seed | Scope | Metric | Bars | Bar-pairs | Gate 1 | Role | Strict + MA24 | Confirmed | Min score |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| S-0833 | index (15) | v3_max | 160053 | 478677 | 0 | 0 | 0 | 0 | 0.499320 |
| S-0833 | index (15) | v3_p90 | 160053 | 478677 | 1 | 1 | 0 | 0 | 0.413888 |
| S-0833 | index (15) | v3_1_excess_p95 | 160053 | 478677 | 4 | 2 | 0 | 0 | 0.385577 |
| S-0833 | all (204) | v3_max | 374826 | 1060158 | 0 | 0 | 0 | 0 | 0.431721 |
| S-0833 | all (204) | v3_p90 | 374826 | 1060158 | 3 | 2 | 0 | 0 | 0.413888 |
| S-0833 | all (204) | v3_1_excess_p95 | 374826 | 1060158 | 14 | 6 | 0 | 0 | 0.376053 |
| S-0839 | index (15) | v3_max | 83137 | 247983 | 0 | 0 | 0 | 0 | 0.589149 |
| S-0839 | index (15) | v3_p90 | 83137 | 247983 | 1 | 1 | 0 | 0 | 0.428234 |
| S-0839 | index (15) | v3_1_excess_p95 | 83137 | 247983 | 0 | 0 | 0 | 0 | 0.454886 |
| S-0839 | all (204) | v3_max | 218439 | 592259 | 0 | 0 | 0 | 0 | 0.589149 |
| S-0839 | all (204) | v3_p90 | 218439 | 592259 | 2 | 2 | 0 | 0 | 0.407139 |
| S-0839 | all (204) | v3_1_excess_p95 | 218439 | 592259 | 0 | 0 | 0 | 0 | 0.431553 |
| S-0374 | index (15) | v3_max | 83137 | 328695 | 0 | 0 | 0 | 0 | 0.503033 |
| S-0374 | index (15) | v3_p90 | 83137 | 328695 | 3 | 2 | 1 | 1 | 0.375890 |
| S-0374 | index (15) | v3_1_excess_p95 | 83137 | 328695 | 5 | 3 | 1 | 1 | 0.346055 |
| S-0374 | all (204) | v3_max | 218439 | 715470 | 0 | 0 | 0 | 0 | 0.483731 |
| S-0374 | all (204) | v3_p90 | 218439 | 715470 | 5 | 4 | 2 | 1 | 0.375890 |
| S-0374 | all (204) | v3_1_excess_p95 | 218439 | 715470 | 9 | 6 | 3 | 1 | 0.346055 |

## Final default exports

- S-0833, review ca8e8e4f14d8, candidates []
- S-0839, review a8ec7c81cdf5, candidates []
- S-0374, review 2a150019f2f9, candidates [{"contract_id": "KQ.i@SHFE.br", "timeframe": "30m", "wall_time": "2024-06-12 14:45", "score": 0.34605512501134056, "true_ma24_p90": 0.2543607643367686, "fb3": 0.999999995871139, "pair_roles": {"(5, 10)": "UNCLASSIFIED", "(10, 20)": "UNCLASSIFIED", "(20, 35)": "FAMILY_TREND_MULTI_RAIL", "(35, 50)": "UNCLASSIFIED", "(50, 60)": "UNCLASSIFIED"}}]

## Contract-scope comparison

- S-0833, all-series M2 top three []
- S-0839, all-series M2 top three []
- S-0374, all-series M2 top three [{"contract_id": "KQ.i@SHFE.br", "timeframe": "30m", "t_star": 1718203500, "score": 0.34605512501134056, "true_ma24_p90": 0.2543607643367686, "source_kind": "futures_index", "dominant_interval": [null, null], "confirmed_at": 1718227800}]

All-series M2 adds no confirmed contract wave beyond the index result. No non-dominant contract is promoted to the default queue.
