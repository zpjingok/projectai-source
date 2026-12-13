# Batch 0 protocol and deferred event schema

No outcome labels are used by this smoke run. No candidate subset filters the all-bar training data.

## Event record contract (schema only, not a populated event library)

`event_id`, `independent_wave_id`, `symbol`, `timeframe`, `phase_id`, `trigger_kind`, `direction`, `decision_ts`, `feature_available_at`, `feature_start_ts`, `raw_history_start_ts`, `observation_cutoff_ts`, `outcome_end_ts`, `status`, `outcome_definition_version`, `active_contract`, `contract_valid_from`, `contract_valid_to`.

Invariants: `feature_available_at <= decision_ts`; feature windows include the completed trigger bar; outcome fields never enter encoder inputs. States preserve fast/delayed success, fast/late failure, unresolved and right-censored records. Shared causal triggers define both successes and failures. Post-hoc smooth segments are discovery annotations only.

Future labels, calibration, clustering, scale/threshold/action selection and all preprocessing learned from data belong inside each outer training period. Purge by actual `outcome_end_ts`, not a fixed guessed number of bars. Different phases/timeframes share calendar boundaries and independent wave groups. No nested-fold claim is made by Batch 0.

Batch 1 pilot: one encoder trained through 2021, downstream 2022 and 2023 reported separately; reserve 2024 for final nested evaluation. A CPU smoke on pre-2022 data is not that pilot.

## Explicit freedom ledger

Architecture: 8 dilated layers, width 64, kernel 3, embedding 128; no learned period embedding in the default arm. Mirror-invariant representation is the default. VICReg uses unnormalized projections; retrieval normalizes separately. Random whole-row masking rate 0.15. Learning rate 0.001, 2 engineering epochs, seed 42, random six-length crops, maximum 1,200 windows. These are engineering defaults, not tuned trading parameters or evidence-backed winners.

Not implemented: shift/noise/dropout augmentation arms, sparse gating, supervised heads, lifecycle mining, exact local price barriers, real-contract execution, account simulation, cluster quality or forecast evaluation. Each belongs to its authorized later batch.

## Data restrictions

Keep local OHLC package and subbars on Mac. Any future Kaggle payload must be anonymized compact training tensors without original contract identifiers or large subbar paths, and needs separate approval. This batch creates no network upload path. The source handoff says the data/minimal code package must not enter GitHub; current deliverables therefore remain local.
