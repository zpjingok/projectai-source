# `research.rule/v1` format

Rules are declarative JSON data. The backend validates every key and operation and never evaluates Python, JavaScript, formulas, or other code. Rules describe candidate chart patterns; a match is not a profitable trade, a tradability finding, or a validated strategy.

This document covers only entry/exit trading rules (`research.rule/v1`). Market-evolution pattern rules use the separate [`research.evolution-rule/v1` format](EVOLUTION_RULE_FORMAT.md) and can only be imported into an evolution strategy.

## Required fields

```json
{
  "schema": "research.rule/v1",
  "rule_id": "example-completed-bar-ma",
  "version": "v1",
  "name": "格式示例 / 未验证",
  "status": "candidate",
  "purpose": "entry",
  "directions": ["long", "short"],
  "decision": "completed_bar_close",
  "conditions": [
    {
      "feature": "ma_spread",
      "params": {"period": 5, "other_period": 20},
      "op": "gt",
      "threshold": 0,
      "offset": 0
    }
  ],
  "boxes": {
    "context": {"bars_before": 8, "bars_after": 3},
    "entry_ma": {"bars_before": 2, "bars_after": 0},
    "entry_candles": {"bars_before": 1, "bars_after": 0}
  },
  "description": "格式示例，未验证；不代表有效策略。"
}
```

`conditions` are ANDed. Every signal is decided at a completed bar close. `offset` is relative to the signal bar and must be an integer from -1000 through 0. Long and short are exact mirrors: multiply each signed feature by +1 for long and -1 for short before comparing with the threshold. Thresholds must be finite numbers. Supported operations are `gt`, `gte`, `lt`, `lte`, and `eq`.

The optional `quality` object currently accepts only `require_warmup_sufficient` (boolean). When true, a candidate signal is eligible only when that signal row has `warmup_sufficient` exactly `true`; earlier rows are still checked by the feature rules' own warmup and data-validity requirements. When false or omitted, this additional source-quality gate is disabled for backward compatibility. Missing or non-boolean values are excluded as signals and reported in scan errors and coverage; an all-missing field must not be interpreted as evidence of no matching shape. This gate is direction-independent and is never mirrored.

## Features

All moving averages are equal-weight simple moving averages (SMA) over completed closes. Missing warmup, incomplete bars, gaps, source-conflicted bars, or non-finite OHLC make the feature unavailable for that candidate. No future bar is used to calculate a condition.

`ma_spread`, `ma_slope`, `ma_pair_slope_min`, `ma_curvature`, and `close_ma_gap` retain their v1 raw-price semantics. Relative features use ratios and are unavailable when their denominator SMA is not strictly positive. Relative thresholds are ratios (`0.01` means 1%).

| Feature | Parameters | Signed value before direction mirror |
|---|---|---|
| `ma_spread` | `period`, `other_period` | `SMA(period) - SMA(other_period)` |
| `ma_relative_spread` | `period`, `other_period` | `[SMA(period) - SMA(other_period)] / SMA(other_period)` |
| `ma_spread_change` | `period`, `other_period`, `lookback` | direction-adjusted `ma_relative_spread(t) - ma_relative_spread(t-lookback)`; no division by lookback |
| `ma_spread_window_min` | `period`, `other_period`, `window` | minimum direction-adjusted relative spread over `t-window+1 .. t`, including the current completed bar |
| `ma_slope` | `period`, `lookback` | `[SMA(period, t) - SMA(period, t-lookback)] / lookback` (price units per bar) |
| `ma_relative_slope` | `period`, `lookback` | `[SMA(period, t) - SMA(period, t-lookback)] / SMA(period, t-lookback)`; total relative change over the lookback, no extra division by lookback |
| `ma_pair_slope_min` | `period`, `other_period`, `lookback` | the smaller of the two direction-adjusted SMA slopes, `[SMA(n, t) - SMA(n, t-lookback)] / lookback`, for `n = period` and `other_period` |
| `ma_pair_relative_slope_min` | `period`, `other_period`, `lookback` | the smaller of the two direction-adjusted relative SMA changes, `[SMA(n,t)-SMA(n,t-lookback)] / SMA(n,t-lookback)`, for both periods |
| `ma_slope_window_min` | `period`, `lookback`, `window` | minimum direction-adjusted relative slope across the `window` bars before the current bar, `t-window .. t-1`; each value is `[SMA(t)-SMA(t-lookback)] / SMA(t-lookback)` and excludes the current bar |
| `ma_curvature` | `period`, `lookback` | `[SMA(t) - 2*SMA(t-lookback) + SMA(t-2*lookback)] / lookback^2` (price units per bar squared) |
| `close_ma_gap` | `period` | `close(t) - SMA(period, t)` |
| `candle_body_ratio` | `{}` | `(close - open) / (high - low)` |
| `candle_wick_balance` | `{}` | `[(lower wick) - (upper wick)] / (high - low)` |

Periods, lookbacks, and window lengths are integers from 1 to 1000. The two periods in each pair feature must differ. For pair-min and window-min features, direction normalization is applied to each value before taking the minimum. Thus `ma_slope_window_min <= threshold` means at least one of the prior window's direction-adjusted relative slopes is at or below the threshold; the signal bar does not satisfy this historical check by itself. A historical `window: 7` checks `t-7 .. t-1`; `ma_spread_window_min` with `window: 8` checks `t-7 .. t`. Every bar in a feature's full dependency interval must be valid and contiguous; a missing or gapped bar makes the feature unavailable instead of being skipped. Relative spread and relative slope require a finite, positive denominator SMA. Candle ratios are unavailable when `high == low`. Other signed features are direction-mirrored with the same +1/-1 rule. Put one condition per candle offset to describe a multi-bar pattern.

## Annotation boxes

`boxes` may include `context`, `entry_ma`, `entry_candles`, `exit_ma`, and `exit_candles`. Each value has `bars_before` and `bars_after`, integers from 0 to 1000. `context` may extend after the signal for explanation only; that future context never enters feature calculation. Entry/exit annotation boxes must end at or before the signal (`bars_after: 0`).

Returned box coordinates are `{start_time,end_time,low,high}`. MA boxes include completed-close SMA values for the standard overlay periods (3, 5, 10, 20, 35, 50, 60), using earlier bars for indicator warmup even when those bars are outside the box. Candle boxes use OHLC lows/highs.

## Storage and scan lifecycle

Save an AI-generated JSON file in a strategy's `rules/inbox/`, then call `POST /api/strategies/{sid}/rules/reload`. Direct submission uses `POST /api/strategies/{sid}/rules` with `{ "rule": <rule object> }`. A `(rule_id, version)` is immutable: identical resubmission is idempotent; different content is a conflict. Scans freeze the full source dataset and rule before matching. They do not calculate PnL or trading performance. Partial coverage, source metadata, warnings, conflict flags, and configured caps remain explicit in the run manifest.

Human feedback is limited to `match`, `mismatch`, `uncertain`, or `pending` for shape agreement. Each feedback revision is appended with compare-and-swap via `expected_revision`; it never changes the frozen match or dataset.
## Quality flag interpretation (shared by all rule formats)

Point rules, process rules (`PROCESS_RULE_FORMAT.md`) and evolution rules (`EVOLUTION_RULE_FORMAT.md`) share the same tri-state parsing for source quality flags: booleans, numeric 0/1 (including 0.0/1.0), and strings `"false"`/`"true"` or `"0"`/`"1"` are recognized. An explicitly present unknown value is unsafe and excludes that row. Legacy absence of optional gap/conflict flags is tolerated and separately diagnosed as unknown legacy metadata; it does not rewrite the frozen source row. Explicit `gap_before`/`is_gap` and conflict flags are reported separately from unknown flags. Every scan records row coverage, evaluated/matched/nonmatching/excluded candidate counts, and reason counts per dataset and run. This is descriptive matching evidence only.

## Variable-duration processes

Entry/exit research may also use the independent `research.process-rule/v1` format described in `PROCESS_RULE_FORMAT.md`. It describes bounded, contiguous stages with variable lengths and optional confirmation conditions. It does not alter the meaning of existing `research.rule/v1` versions. Compare condition values, stage boundaries, and confirmation times against the research implementation on the same frozen input before treating an imported rule as an accurate reproduction.
