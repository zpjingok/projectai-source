# Batch 1 r4-draft research definition

Status: RESEARCH_DEFINITION_FROZEN; not a formal package/data freeze. Authority: ZPJ-approved specification relayed by Astra on 2026-12-13. No upload, cloud connection, real-data training, Git operation or <=2024 outer evaluation is authorized in stages 0–1. No 2025+ market data may be read.

## Hypothesis and inherited estimand
At W128, self-supervised pretraining improves the same-cohort event-library barrier AUC relative to matched initialization and immutable B0. Inherit `handoff/kaggle_foundation_r3/PROTOCOL.json`: primary task, immutable 18D+84D B0 OOF, sample minima, 90 hypotheses, paired wave/fold bootstrap 20000 seed20261213, Holm alpha .05 and 2024 already-viewed identity. No inner-fold selection in this batch. No old protocol, saved OOF, event ID, label, fold or legacy code is changed. This is a new frozen operational batch definition; no data fingerprint is included at this stage.

## Fixed pipelines and parameters
W128 only; M0=first5, M1=first38, M3=first83 of ordered89; B1/B2 × seeds17/43/89 =18 pipelines. Encoder output raw112 even+16 odd. Only supervised training/downstream use concat(even,side*odd).

B2: nine cloud unlabeled runs, eligible endpoints <=2019, each8 epochs×600 steps×256 windows, Adam lr.001, cosine, AMP, clip1. Same WO04 dual views (last4–12 rows vs15% block masking) and dependency closure. Reconstruction on hidden&valid entries: within-group means, equal nonempty-group means for M0/distance/slope/curvature/gap/velocity/opening/role. Add .5×VICReg (25 invariance+25 variance+covariance). Uniform original-stride eligible endpoints sampled with replacement, entire window pretrain_mask=1. AMP skipped updates are not replaced; >5% skips is engineering anomaly requiring adjudication. Save initialization before first optimizer step; downloaded init/pretrained must verify every tensor. B1 uses init and B2 pretrained with same layer+seed.

Stage5 only: Mac18 supervised fine-tunes on5025 resolved <=2019 events: decision/outcome_end<2020, available_at<=decision, shared-wave purge;5054 minus29 short W128 histories. Report class counts. Matching seeds, linear heads, independent derived shuffle seeds; fresh AdamW lr.0005 wd.0001; unweighted BCE; batch128 drop_last=False;40 steps×30 epochs=1200; per-step cosine, clip1, fp32 CPU. Final checkpoint only, all layers fine-tuned, discard head. Then freeze encoder; per-outer-fold train-only scaler+logistic C1 following B0; history>=128; all5457 OOF rows remain unchanged.

## Audit matrix and hard stops
All applicable stages (initial/pretrained/fine-tuned): future and suffix<=1e-6; mirror/scale<=1e-5; all-masked output finite; reject any nonfinite tensor. Initial B1 fingerprint/anchor N/A and rank diagnostic. B2 pretrained cutoff+fingerprint hard; W128 anchor<=1e-5; effective rank>=45 hard. Rank uses4096 fixed unique <=2019 eligible W128 endpoints, fingerprint index; raw112 shape covariance eigenvalue entropy. Fine-tuned rank/fingerprint/anchor recorded; both arms end-to-end probability mirror<=1e-5 checked separately per fold hard. Three-seed audit is arm-level hard and first arm N/A. Any rank failure pauses whole batch. Causality/mirror/scale/cutoff/fingerprint failure stops whole batch. Three-stage rank drift, cosine, annual distribution, Brier/AUC are diagnostics only.

## Budget and sequencing
Total20h including failures/retries,12h manual review. Platform hard limit3h per arm. Platform interruption retries once; deterministic OOM/NaN/data errors do not retry. First M3-B2 seed17 runs independently, then mandatory stop before any fine-tuning. Later8 pretrains use two independent GPU processes; budget=t_first+sum(max(pair))+overhead+retry reserve. Trim M1 before M0; never trim seeds.

## Batch decision priority
At batch close calculate Holm once over all90, absent p=1. A valid comparison with delta>=.02, lower95%CI>0 and Holm<=.05 promotes. Otherwise, only if all three layers B2-B1 positive and their mean>=.01, report consistency clue permitting application for a new study. Trimmed/missing layers cannot establish this clue. Otherwise insufficient evidence and stop. Any hard failure cancels affected comparison as ENGINEERING_INVALID. Preserve decision_at_batch_close permanently; append final_full_family_result, which may separately mark later promotion. Changed research definitions require a new hypothesis.

## Stage0 synthetic acceptance
High-rank/low-rank/NaN fixtures; inactive-channel perturbation; mask=0 perturbation counterfactual; complete synthetic supervised fine-tune timing using1200 steps. Stop if a single run exceeds2h. Synthetic fixtures are not real training evidence.

## Stage1 local packaging acceptance
Use foundation_r3.adapter.features89 including numeric-domain guard. Old v3 mapped sources279 receive fresh random anonymous IDs. Package <=2021 only with no symbol/timeframe/timestamp labels or mapping. valid_bits/window_ends and pretrain_mask<=2019. Transfer symbol intersection=0. Multiday boundary uses available_at. Verify row/endpoint counts; independently recompute mask proportions and monotonicity. fp16 valid entries: per-channel p99/max/over-threshold relative error .0005; near-zero abs(reference)<.001 uses absolute error only. Reject nonfinite; verify role consistency, ordered names/parity/horizons. Manifest contains file+sha256 only, aggregate fingerprint and bytes recorded outside package. Failure stops. No upload and no formal freeze until Astra review.
