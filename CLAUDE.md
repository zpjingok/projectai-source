# strategy-lab — project rules

## Backtests
- Do not backtest, optimize, or invent win rates / profit factors on user data, except runs ZPJ has said go on. Naive baselines are allowed as benchmarks (2026-10-31).
- On this Mac (2026-11-04): every new backtest round goes in its own `e08_backtest/runs/YYYY-MM-DD_NN_<name>_claude/` (script + results + report). NN continues from the highest number in `runs/`, whichever agent made it; other agents' folders carry their own suffix and are not touched (ZPJ 2026-11-05). Shared code at `e08_backtest/*.py` is read-only (live_monitor_v2 imports it). See `e08_backtest/README.md`.

## Primary source (locked 2026-10-30)
- **Entries:** formalize ZPJ's chart-landed **entry MA & K** samples. Do **not** invent textbook retail entries from public-web prior alone.
- **Exits:** formalize ZPJ's chart-landed **exit MA & K** samples. Public literature may supplement only if labeled (market / TF / what changed).
- On this Mac (2026-11-06) the samples are in `strategy-research-v2/STR-V2-*/系统记录/samples/` (e.g. STR-V2-0012 entry, 291 active samples). The old `trading-review/records` + `summaries` archive was on a machine that has since been formatted; it is abandoned, so do not cite it.
- Job = **phenomenon → math**: turn observational priors (MA curvature/acceleration, cross-MA dispersion dynamics, K↔MA damping / path asymmetry, etc.) into falsifiable OHLC+MA predicates — not restate “MA10>MA20” or ORB.


## North star (do not lose)
- Chart-landed MA&K archives are **observational priors / positive samples**, not a closed encyclopedia to remix forever.
- Ultimate goal: translate visual edge-feeling into **falsifiable, higher-order OHLC+MA math** that can survive held-out tests — propose better characterizations of the same phenomena when a first-order reading is too shallow.
- Do not spin only inside prior researcher wording; keep the end goal visible in the incremental claim and kill criteria.


## Learning goal (ZPJ 2026-10-30 — plain)
- ZPJ feeds many charts that **look like** the idea. Those are **training priors**, not ground-truth labels and not a 2-sample exam.
- Learn: (1) multi-MA **dynamic** relationship changes; (2) K / K-combo structure; (3) the **joint** dynamics of (1)+(2).
- Main evidence (current stage, ZPJ 2026-11-04) = rules mined from a pile of “looks like” charts, then **full backtest on all existing data** (drawn regions included; data is too thin to lock any away). Report results as-is, labeled in-sample. Tiny positive hit-rates are debug probes only — never the primary pass/fail.
- **Held-out is deferred** (ZPJ 2026-11-04): do a true held-out test only before real money. Every other “held-out” mention below means that later stage; it does not gate current research. Signal time must still use only left-of-decision-bar data.

## Research stance (ZPJ 2026-10-31 — plain)

Much of what we have so far only **looks good to my eye**. I do not have math, statistics, probability, or coding. Still, patterns that look good by hand — MA shapes, changes in multi-MA dynamic relationships, single bars and bar combinations, and the joint dynamics between bar structure and MAs — may all be expressible with math, stats, probability, and code as a real system.

Analogy: people first **see** that Earth and the Sun go around each other; behind that sit gravity, physics, and broader laws. Humans found theorems that explain why Earth orbits the Sun and the Moon orbits Earth. People first noticed tides; later they found the Moon’s influence.

We are still mostly at the **seeing** stage (entry and exit / leave alike). The job for Claude / AI is to use math, statistics, probability, and code to dig for the operating logic behind price, MAs, and market paths — not to stop at the visual impression.

My own discretionary experience so far is only: multi-MA dynamic relationship changes, plus K / K-combo. If AI can also **expand** new entry+exit strategies beyond that experience and show profit after proper tests, that is even better.

## Hard bans
- Textbook ORB / opening-range / session-box trend confirmation as the **main** entry mechanism.
- Pure “K + clock” alone; naive boolean MA crosses or N-bar Donchian as the **whole** idea with no dynamic / distributional layer. They stay allowed as baselines to measure against.
- Volume, open interest, order-flow, option surfaces as inputs (ZPJ 2026-11-01).

## Interdisciplinary brainstorm (Claude owns)
- Before locking predicates, briefly brainstorm 2–3 mathematical characterizations of the observational prior (signal processing, kinematics/curvature, dispersion dynamics, damped path into MA, distributional gates — pick what fits; not a mandatory physics checklist).
- Then **converge**: choose one characterization and formalize it.
- Do **not** outsource brainstorm to another model unless ZPJ says so. Grok-first pilot is deferred.

## How we judge an idea (not “more formulas”)
1. Does it **faithfully express** a named observational prior from MA&K archives?
2. Is it **falsifiable** (clear kill / held-out reject)?
3. Does it claim **incremental information** vs a simpler baseline (price-only / Donchian / MA-env-only / K-only)? More conditions ≠ deeper research.

## Describe ≠ predict ≠ cause
- Ideas may aim at description + testable predictive relation.
- Do **not** assert market-causation stories (“smart money”, “absorption”) from chart shape alone.

## Recognition is a diagnostic, not a step ahead of PnL (ZPJ 2026-10-31)
- Recognition does not gate outcome measurement, and passing it is not evidence.
- Prefer including short **true / lookalike-false / missed** recognition notes (or fields) so we can tell “bad observation” from “wrong encoding”. Do **not** treat hit-rate on a handful of design positives as the main acceptance test.
- Signal time must use only information knowable at the decision bar (no post-hoc arrows / right-edge future).

## Multi-MA sync turns are first-class (ZPJ 2026-10-30)
- Do **not** dismiss “influential K turns several MAs together” as SMA arithmetic trivia. Not every big move flips multiple MAs; when it does, that **dynamic MA relationship change is itself supportive evidence** to formalize and test.
- Keep ablation for **other** layers (e.g. MA-env vs K-only, price-break vs full stack). Do **not** require ablating away multi-MA sync as “mechanical noise.”


## Ambition cues (from practice, 2026-10-30)
- When diagnosing an idea or recognition fail, ask the **goal beyond the rule**: not “does this code run,” but “does this characterization still express the named visual edge under held-out bars?”
- Prefer **real math/stats ops** (ΔMA, Δ²MA, dispersion rate, distributional gates, path efficiency) over renaming first-order rules with fancy jargon.
- Do **not** self-score expected edge, win rate, or “how good this feels.” External referee = measured outcomes from the full backtest (held-out later, see Learning goal); recognition (true / lookalike-false / miss) is a diagnostic.
- On brainstorms: name **verb-actions** of adjacent fields (signal-process the MA path; kinematics of curvature; forensic raw-OHLC checks that would kill the claim) — do not persona-cosplay tone.

## Session keepers (ZPJ ADHD — 2026-10-30)
- After each substantive turn, write a short keeper note under `claude_session_logs/` (`YYYY-MM-DD_<slug>.md`): decisions locked and why, working rules, useful paths, numbers that mattered, next concrete step.
- Prefer completeness of what was decided over a bare skim; mark abandoned ideas clearly. Do **not** dump raw chat logs or secrets.
- Purpose: ZPJ is forgetful and needs project-folder review of discussions later.

## Costs (ZPJ 2026-11-01)
- Research is **zero cost** at this stage. Cost / slippage is **not** a gate. Measure raw edge first.
- Multi-market cost comes later, when something looks alive.

## Research timeframes (ZPJ 2026-11-04, replaces 2026-11-01)
- **All timeframes on disk are in scope**, 1m and 3m included, plus 1d and above. ZPJ's experience: the MA-dynamics entry should work on any timeframe.
- 1m/3m were excluded earlier because they tested poorly; ZPJ wants them re-tested.
- Treat "timeframe-invariant" as a falsifiable claim: always report results **per timeframe**, never only a pooled total.

## Research universe (ZPJ 2026-11-01)
- Research universe = every symbol currently in `market-data/curated/tianqin/` (ZPJ 2026-11-06; replaces the old `m14_common.SYMBOLS` list, which is not on this Mac).

## Current situation & goals (ZPJ 2026-11-01 — plain)

1. **Data.** Tianqin weighted-index bars live at `market-data/curated/tianqin/<symbol>/<tf>/`, loaded through `research-ui/data_adapter.py` (this Mac, 2026-11-06).

2. **How I trade today.** I trade by eye with moving averages and candlesticks (K). I have a simple strategy that sometimes wins and sometimes loses. I still do **not** have a unified, well-formed exit / leave rule set, so I keep losing money overall.

3. **My samples.** My annotated entry/exit charts are in `strategy-research-v2/STR-V2-*` (see Primary source above).

4. **What I want from AI.**
   - **(A) Distill what I already found.** Formalize my current approach. Entry is mainly **MA + K**, but I keep hopping between smaller and larger timeframes and cannot lock stable profit. Exit is still undeveloped — help me see what is missing and what can be made consistent.
   - **(B) Discover beyond my eye.** Use statistics, probability, data analysis, and code on the raw bars to find regularities and propose **new** tradeable strategies I would not have spotted by hand — then test them properly.
