# Exit Research — Current Summary

Updated on November 3, 2026. Owner ZPJ.

This document summarizes the decisions in the exit-research discussion and the current workbench implementation. It is a dated overview. The project requirements and handoff remain the maintained sources for implementation status.

## Research objective

Help a trader with extensive visual chart-reading experience turn observations about moving-average behavior into testable holding and exit rules. The intended progression is visual observations, AI interpretation and comparison, computable candidate rules, historical testing, and out-of-sample validation. Sustained profitability remains an outcome to evaluate through that process.

The immediate task is to capture what the user sees with keyboard shortcuts and highlighted MA segments. Samples accumulate for later AI analysis. Typing explanations and labeling every candle are unnecessary.

## Research concept

The MA exit study is now called **Post-entry MA Evolution**. It uses the existing exit-MA study identity `STR-V2-0014`. It has an independent entry point under exit research and can also be opened directly after saving an entry-MA sample. General market-evolution research remains a separate workbench area.

One study collects three observation states.

| State | User meaning |
| --- | --- |
| Healthy | The selected MAs are developing favorably for the assumed position. |
| Adverse | Their dynamic relationship is deteriorating. |
| Uncertain | The user cannot yet classify the development. |

An entry setup can deteriorate immediately. Healthy development is optional in the sequence. Adverse development can subsequently recover or worsen. Preserve each observation at its own time so AI can examine these different paths.

The preceding trend matters, including portions the user did not highlight. MA20 and MA35 are examples of the relationships being studied. Other MA combinations are supported.

The user's examples include a faster MA flattening after a developed trend, both fast and slow MAs slowing, and a faster MA continuing upward while the slower MA loses momentum. In that last situation, the slower MA may later regain upward momentum, or the faster MA may weaken too. These descriptions are research hypotheses to express in measurable terms. Long and short cases should be studied as directional mirrors.

Potential applications include continuing a position, considering an exit, and rejecting a smaller-timeframe entry under adverse higher-timeframe conditions. An adverse label alone does not specify which trading action to take.

## Current annotation workflow

| Control | Action in Post-entry MA Evolution |
| --- | --- |
| `1` | Highlight the post-entry evolution of one or more MAs. |
| `2` | Optionally highlight entry-background MA segments. |
| `3` | Optionally mark a completed candle where an exit is being considered. Select the tool again and click the same candle to cancel, or another candle to move the point. |
| State buttons | Select Healthy, Adverse, or Uncertain. The state can also remain unselected. |
| `W` / `E` | Manually select long / short position direction. |
| `S` | Save the current observation. |

The default is a single evolution segment, potentially containing several highlighted MAs. A two-part observation adds an entry-background segment. The system derives the overall range covering both parts, so a third manually drawn overall interval is unnecessary.

The latest interface revision removed the separate position-intent panel and its `5–8` shortcuts from modern observations. Earlier samples retain their recorded intentions. The optional exit-consideration point remains available on the drawing toolbar.

## Continuing from entry research

The regular entry-MA drawing toolbar now contains Trend MA Brush (`1`), S-MA Brush (`2`), and Pullback-end Point (`3`). After drawing the entry setup, the user can choose **Save Entry and Continue Drawing Evolution**.

1. Save the entry sample through that button.
2. The workbench opens a linked evolution draft on the same chart and carries the entry direction.
3. Eligible trend and S-MA segments become the entry background automatically.
4. The evolution brush is selected automatically. Draw the later MA segments directly.
5. Choose the observation state and save the evolution separately with `S`.

Use `2` only when additional background needs to be drawn. An already saved entry sample can also be used to start a linked evolution observation.

Automatic background transfer requires a known entry cutoff. The current code uses an existing entry time first, then the pullback-end point. In the regular simplified workflow, mark the pullback-end point with `3`. If both timestamps are absent, no background segments transfer automatically.

The carried background is clipped to the cutoff. For an existing entry recorded at a candle's open, only earlier completed candles are carried. Source entry annotations retain their original extent. Highlighted portions beyond the cutoff must be considered separately when drawing the evolution.

One entry can have multiple evolution observations. For example, save an adverse observation, then add a later healthy observation. Each child references the entry sample and its exact revision. Editing an observation creates a revision, while recording a later observation calls for a new child sample.

The dedicated Live Monitor V2 frozen-signal import currently requires saving the entry first and reopening it from saved samples before continuing into evolution.

## Position direction

Linked observations inherit the entry direction. Independent observations suggest direction from the selected fast and slow MAs at the background endpoint, or at the evolution start when no background exists. A fast MA above the slow MA suggests long, and below suggests short. Equal values or insufficient data leave direction unknown. The user can override the suggestion.

The reference time anchors the position context. A later crossover should not silently reverse that context.

## Saved evidence and time boundaries

The implementation records highlighted MA periods and segments, observation state, direction, optional consideration point, interval ranges, and frozen market-data identity. Linked observations also retain the source study, sample ID, and revision.

AI should use the observation's cutoff evidence. The optional consideration point defines the cutoff when present. Otherwise, the evolution segment's last completed candle defines the observation cutoff. This default endpoint represents the observation boundary.

An earlier consideration point may precede the end of the highlighted evolution. In that case, the full segment's state is withheld from the earlier cutoff evidence. Subsequent prices and later labels belong to outcome evaluation. Entry analysis uses the source entry's own historical cutoff.

## Planned AI research loop

After enough diverse observations have accumulated, AI should summarize the MA relationships across cases and propose measurable features. Candidate features may include changes in slope, curvature, relative spacing, and how fast and slow MAs accelerate or slow together. Thresholds remain to be investigated.

Compare similar-looking cases that deteriorate, recover, or remain healthy. AI should explain its interpretation in terms the user can correct. The user can continue supplying highlighted examples as the main input.

Then freeze candidate definitions and test their recognition and subsequent outcomes on separate data. Account for overlapping events, multiple timeframes, transaction costs, and execution assumptions when assessing trading performance. Exit effectiveness and entry filtering require explicit evaluations.

The current feature provides observation capture and storage. Automated case matching, learned exit rules, and validated profitable execution remain future research work. No minimum sample count has been agreed.

## Implementation and verification status

The core feature was planned and independently reviewed with Astra and implemented with GPT-6.1 Sol. The November 2 handoff records live-browser checks for independent and linked observations, saving and reopening, multiple children per entry, direction suggestions, and cutoff behavior. It also records API and regression checks.

Later checks covered removal of the intent panel, optional point movement and cancellation, and the simplified entry toolbar. Existing samples and the daily aesthetic-review workflow were included in compatibility checks.

These are previously recorded implementation results. This summary was prepared by reviewing the current workflow, handoff, and background-transfer code. No new trading-performance evaluation was performed for this document.

## Project references

- [Current requirements](行情标注研究界面_需求.md)
- [Operating workflow](WORKFLOW.md)
- [Implementation handoff and verification evidence](strategy-research-v2/handoff.md)
- [Workbench implementation](research-ui/static/app.js)
- [Post-entry evidence handling](research-ui/post_entry_evolution.py)
- [Simplified evolution interface](runtime/tests/post-entry-ma-20261102/sidebar-simplified.jpg)
- [Simplified entry toolbar](runtime/tests/entry-ma-toolbar-20261102/verified.jpg)

The original user-supplied chart examples are described above. The linked interface images are implementation-verification screenshots.
