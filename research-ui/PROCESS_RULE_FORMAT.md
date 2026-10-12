# Process rule format: `research.process-rule/v1`

Process rules describe an ordered, contiguous sequence of completed-bar stages for research review. They do not establish profitability, tradability, or readiness for automatic execution.

Each rule has `rule_id`, `version`, `name`, `status: candidate`, `purpose: entry|exit`, `directions: [long|short]`, `decision: completed_bar_close`, `dedup: first_confirmation`, and `stages`. Each stage has `id`, `name`, `min_bars`, `max_bars`, `max_failures`, and `conditions`. Conditions use the causal features and operators defined in `RULE_FORMAT.md`, without an offset; this includes `ma_pair_slope_min`, which requires both moving-average slopes to be evaluated directionally before taking their minimum. A stage consumes between its minimum and maximum number of consecutive bars. A bar where any condition fails counts as one failed bar; up to `max_failures` such bars are tolerated. An invalid or unknown-quality bar interrupts the candidate and cannot be tolerated.

Stages are contiguous, ordered, and non-overlapping. The final stage ends on the confirmation bar. There may be at most eight stages, and the sum of all `max_bars` values may not exceed 256. The matcher uses a deterministic bounded search: earliest start first, then shortest valid stage lengths first. `confirmation_conditions`, when present, are independent completed-bar checks on the final bar (for example, an MA3 confirmation); failure is retained in `component_results`.

The matcher emits only the first false-to-true confirmation transition for each direction. This is a deduplication convention, not evidence that the market event itself is unique.

Outputs retain the common match fields `signal_time`, `signal_source_time`, `signal_index`, `direction`, and `conditions_evaluated`. `process_stages` contains ordered stage objects with `id`, `name`, `box` (`start_time`, `end_time`, `low`, `high`, and indices), `conditions_evaluated`, and `failures`. `overall_range` uses the same box shape. `component_results` records stage and optional confirmation-condition results.

Quality flags are tri-state. Boolean, numeric 0/1 (including 0.0/1.0), and strings `"false"`/`"true"` or `"0"`/`"1"` are recognized. Present unknown values are unsafe and exclude the bar. Legacy absence of optional gap/conflict fields is tolerated, recorded as unknown legacy metadata in scan diagnostics; it is distinct from an explicit gap/conflict. Raw frozen rows are never modified. Diagnostics are stored per dataset coverage and per run.
