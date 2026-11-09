# 2026-11-06 — Replacing 每日审美复核 (discussion only, nothing built)

## ZPJ's direction
- The old daily aesthetic review (`/aesthetic.html`, built for machine learning of chart shapes) is no longer needed, because there are new models now. **Replace the feature, and give it an English name.**
- The new feature does two jobs:
  1. Take a backtest model from `e08_backtest/runs/` and show its picks for ZPJ's manual review, to help the model evolve.
  2. Bring in the offline labeling HTML pages Claude made in run folders.
- **Discuss first, no building.**

## Inputs read
- Spec: `handoff/TASK_每日审美复核改造_双图联动与E3新模型施工规范.md`
  - Written by another agent, from conversation db5f5eb7.
  - Proposes: E2/E3 candidate pool, macro chart on top + micro chart below with a time needle, a grey veil over bars after the trigger, percentile bars borrowed from entry_anatomy.html, 1/2/3 hotkeys, labels saved to `AES-审美复核/e3_expert_labels_<date>.json`, then a second-level filter trained from the Bad labels.
- Conversation summary: `shotcut/conversations/2026-11-06_每日审美复核双周期改造方案与E3模型进化交接_01.md`

## Fact-check of the spec (Claude, 2026-11-06)
- "PF 1.44~1.48 on 120m->10m" is **palm oil only**. Run 41's 15-symbol average for E3 120m->10m is **PF 1.15** (M0 1.09). For 120m->30m, E3 averages 1.16 (M0 1.13). Source: `e08_backtest/runs/2026-11-06_41_审美进化E2E3_15品种指数全检验/README.md`.
- "DCE.p2701 real contract, 2-tick slippage, PF 1.44 / reverse PF 0.93 → edge absolutely confirmed": **no run folder on disk contains this test**. Not verifiable.
- Run 40 re-check (`runs/2026-11-06_40_run38_reverify_claude/`) covered run 38's M0/M4/M5/M6, not E2/E3:
  - The trigger did not beat a random entry in the same environment.
  - The reversed direction was also PF > 1.
  - The macro-curvature layer showed no gain.
  - Per [[baseline-framing]]: this is attribution, not a kill. E2/E3 have not had this check yet.
- "Raise PF from 1.44 to 1.80" is a self-set target. CLAUDE.md says no self-scored edge, so it shouldn't be in the spec.

## Facts that shape the design
- **Old code can't be deleted.** `live_monitor_v2/frozen_resources.py`, `e08_backtest/dual_engine.py` and `e08_backtest/scorer_v5.py` import `research-ui/aesthetic/` (the scorer). Only the page and the nav link can be retired.
- Old data (read-only, keep): `strategy-research-v2/AES-审美复核/labels.jsonl`
  - 2318 events → about 1967 current labels.
  - Plus models, queues and captures.
- The labeling pages in run folders are offline and save marks to localStorage. Getting marks out = click Copy → paste into chat → Claude saves the JSON. A server-side save in the workbench removes that manual step.
- Pages in run folders:
  - `24_入场解剖演示_claude/entry_anatomy.html`: percentile bars.
  - `29_k_geometry_claude/k_templates.html`
  - `37_sample_process_types_claude/process_types.html`
  - `38_b_type_dynamics_claude/label_b.html` + `label_batch2.html`: good / doubtful / bad + note + Copy. Results are in `zpj_labels_20261106.json`.

## Claude's proposal (not decided)
- **Architecture: "review pack" files.**
  - A run writes a pack JSON: candidates, macro + micro bars up to the trigger, the bars after, features and percentiles.
  - The workbench only displays the pack and saves labels. No backtest code goes into the workbench, so the dependency boundary stays clean.
  - The same format can hold E3 picks, live_monitor_v2 signals, and the label_b-style sample batches.
- **Labeling honesty:**
  - Label before revealing the future bars; reveal comes after labeling.
  - Mix in some blind same-environment random bars as a control.
  - Keep one candidate per move.
  - Use a time-ordered split when inducing filters from the labels.
- **Name candidates:** Model Review (recommended), Signal Review, Trigger Review.
- **Old page:** hide it and keep the code, since the live monitor V2 and e08 depend on the scorer.
- **Phases:**
  1. Pack format + one pack (E3 120m->10m) + dual chart + veil + 1/2/3 + server save.
  2. Percentile panel.
  3. Import the old HTML-page labels and other pack types.
  4. Claude analyzes the labels → proposes a filter → new backtest run.

## Open questions for ZPJ
1. Name
2. Which model first
3. Old page: hide or delete
4. Random controls yes/no
5. Whether to correct the spec

## ZPJ decisions (2026-11-06, later the same day)
- **Name: Model Review** ✅
- **Old `/aesthetic.html`: hide** (page + nav entry). Keep the `research-ui/aesthetic/` code, because `e08_backtest/dual_engine.py` and `scorer_v5.py` import it. Keep the old labels read-only.
- **No random blind-control charts**: ZPJ doesn't want to look at random charts any more.
- **Live monitor V2 is dropped**: ZPJ isn't keeping it (results weren't good), so it's not a candidate source. Removing V2 from the workbench's live panel is a separate cleanup, not done yet.
- ZPJ agreed the "PF 1.80" target doesn't belong in the spec.
- **Spec corrected** (ZPJ ok): `handoff/TASK_每日审美复核改造_双图联动与E3新模型施工规范.md`
  - A dated decision block was added at the top.
  - 【更正】 notes were added in section 1: the palm-oil-only PF figures, the unverifiable p2701 / flip 0.93 claim, the run 40 attribution result, and the deleted 1.80 target.

## New facts
- **Run 42 by another agent (antigravity)**, in progress with no README yet: `e08_backtest/runs/2026-11-06_42_六大Bug修复与单变量消融基准_antigravity/`.
  - It fixes 6 bugs in run 41's E3: the `or probe_wick` bypass, an unsigned sweet spot, an unbounded `touch_ma`, a fake slope acceleration, same-bar trailing-stop order, and the flip test.
  - It re-tests one layer at a time, B0 random → S0…S5.
  - So E3 isn't final, and Model Review packs must not depend on the model version.
- CLAUDE.md now has the "Backtest Engineering & Single-Variable Ablation Rules (locked 2026-11-06)" section, added from that work.

## Mockup built (ZPJ asked "先做个样式一起看")
- File: `e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/model_review_mockup.html`. Double-click to open; it's offline.
- Uses real Tianqin bars, 5 candidates.
- **The trigger is a placeholder rule, not E3**, and the percentile tracks are demo definitions. See that folder's README.
- Shows:
  - macro chart on top with a needle inside the still-forming macro bar
  - micro chart below with the trigger bar highlighted
  - **future bars not drawn until labeled**, with the price scale using only visible bars. A semi-transparent veil would leak the shape, so this departs from the spec's 半透明 veil.
  - 1/2/3 keys, Bad reason chips, a "changed after reveal" flag
  - pair chips, an empty state
  - a "Sample batches" tab placeholder for stage 3
- Checked with a Node fake-DOM script:
  - the veil hides bars before labeling, and the right number of bars is drawn
  - labeling reveals the bars
  - the hindsight flag works, and so do "next" and the filter
  - no external URLs in the file

## Mockup v2 (ZPJ feedback round 1, 2026-11-06)
ZPJ asked for these, and all are done in `runs/2026-11-06_43_model_review_mockup_claude/model_review_mockup.html`:
1. **More bars, mouse-wheel zoom.**
   - Loads 300 micro + 60 after, and 200 macro.
   - Defaults are 90 macro and 140 micro; the wheel changes the count per chart, with a minimum of 20.
2. **Use entry_anatomy.html's small squares.** These are the per-bar score strips: one row per feature, one cell per bar, under the micro chart and boxed at the trigger column. They replace the single percentile bars, and the right panel now shows just the trigger-bar values.
3. **Show the backtest result after reveal.**
   - JS port of run 42's `simulate_trade_list` (rules in the run 43 README).
   - **Cross-checked against run 42's Python on 10 trades, all identical.**
   - The chart shows the entry line, the red dashed stop and the exit dot with R; the side panel has a result card.
4. **Drawing tools for Bad.** Line / Level / Box / Undo / Clear on both charts. When the label is Bad, the toolbar gets a red outline.
5. **Re-mark entry.** Click a micro bar; after reveal, the same exit rules score your entry. Anything done after the reveal is flagged as hindsight.

## Round 2 feedback (2026-11-06)
- **ZPJ: drawing should use the workbench's highlight pen (高亮笔) on MAs, with notes.**
  - Fact: the workbench pen saves `ma_segments`, each with `{id, period, start_time, end_time, note ≤5000 chars, semantic_role}`. Entry roles are `trend_context` / `pullback_end_evidence` / `unclassified`. The server recomputes points from frozen bars (`research-ui/ma_annotations.py`).
  - Claude's proposal: replace Line with the MA pen. Keep Box and Level, each with a note. Use the same `ma_segments` format, so filing into a strategy needs no conversion.
- **ZPJ: can labels also be filed straight into the strategies? He hasn't thought it through; asked Claude to think.**
  - Strategies now:
    - STR-V2-0010 entry K-好K (candles)
    - **STR-V2-0012 entry MA S-Trend-Pullback-Resume**
    - STR-V2-0013 exit 危险K
    - STR-V2-0014 exit 均线离场
    - STR-V2-0015 evolution NiceTrend
  - Claude's proposal:
    - Every label stays in Model Review's own store.
    - On a **Good** card, an opt-in button "File to strategy 存入策略" files it into the matching strategy (MA entry → 0012, K entry → 0010) as a normal frozen sample, with ma_segments and notes. It's **tagged `source: model_review` + pack + candidate id**, so stats can always separate machine-found charts from his own hand-picked ones.
    - **Bad cards are not filed** into entry strategies. They are negatives of the model, not samples of his strategy, and stay in Model Review as hard negatives.
    - Precedent: the live monitor already files machine signals into 0012 (S-0217…S-0293).
- **ZPJ didn't understand question 2** (re-marked entry after the trigger). Simpler proposal: a **"wait & step" (等确认, 逐根揭开) mode**. Before the reveal, step forward one bar at a time and click the entry when you'd really get in. No hindsight, because later bars stay hidden. This removes the need to decide how to treat after-reveal entries.
- Strip features: ZPJ says either way is fine. **ZPJ has evolved his strategy again**; that will be discussed when a model is brought in. Focus on style for now.
- **No building** (workbench). Mockup changes are style research.

- **ZPJ: where do Claude's earlier labeling HTML pages fit — here, or a separate module?**
  - Claude's proposal: **same module, 2nd tab "Sample batches 样本批次"**, not a separate module.
  - It reuses the same parts: dual chart, strips, MA pen + notes, 1/2/3 keys, server save. Only the *source* differs:
    - Model picks = a model finds charts and ZPJ judges them.
    - Sample batches = Claude puts together a set of charts to test one idea, and ZPJ judges them. Examples: run 38 label_b (20 Type-B entries, good / doubtful / bad), run 24 entry_anatomy (pick "your entry"), run 37 types.
  - Both are just review-pack files with a `kind` field. This kills the Copy → paste-into-chat step.
  - Old exported marks (`runs/…24…/zpj_labels_20261105_2053.json`, `runs/…38…/zpj_labels_20261106.json`) can be imported read-only.

## Round 3 decisions (ZPJ 2026-11-06)
- **No box, no level line.** ZPJ: AI can find wicks and prior highs itself; he doesn't need to draw them.
  - ~~Box / Level / free Line tools~~: **abandoned**.
- **Pens = the workbench's existing ones** (all exist today):
  - 趋势线笔: `trend_context`, key 1 in the workbench
  - S 线笔: `pullback_end_evidence`, key 2
  - 入场后演变笔: `post_entry_evolution`, which hints at the exit zone. Only STR-V2-0014 (exit MA) accepts it, linked to an entry sample via `linked_entry`; see `research-ui/post_entry_evolution.py`.
  - 离场 K 线: exit-candles
  - The workbench already has 「保存入场并接着画演变」 (entry → evolution link).
- **Better entry: no step-by-step reveal.**
  - ~~"wait & step" mode~~: **abandoned**. ZPJ: too slow with this many samples.
  - Instead: after labeling (e.g. Bad), the later bars are shown. If there's a better later entry, click it; otherwise don't.
  - The "marked after reveal" fact is still recorded in the data quietly; no warnings in the UI.
- **Filing, as proposed:**
  - Entry pens + Good card → 0012.
  - Bad card + a better re-marked entry → that entry is ZPJ's own entry, so it can go to 0012 too.
  - Evolution pen → 0014, linked to that entry sample.
  - Exit K → 0013.
  - All carry the `source: model_review` tag. Opt-in by button, not automatic.
  - Whether 0013 supports linking to the entry sample: check at build time.
- **Open: key clash.** The workbench uses 1/2/3 for pens; the spec uses 1/2/3 for Good/Bad/So-so.

## Round 4 decisions (ZPJ 2026-11-06)
- **Label keys: Q = Good 好, W = Bad 差, E = So-so 一般** (ZPJ's choice).
  - Note: in the workbench's drawing page, W/E set long/short. Model Review doesn't need direction keys (the model sets direction), so it's OK.
- Pen keys follow the workbench:
  - **1** 趋势线笔
  - **2** S 线笔
  - **3** 回调结束点
  - **4** 入场后演变笔 (after reveal only)
  - **5** 离场K线 (after reveal only)
- Other keys: R = re-mark entry, S = file to strategies, ⌘Z / U = undo, Space = next. Workbench keys checked: 1–8, W/E, S, Tab, Esc, ⌘Z.
- No objection from ZPJ to the filing map → treat it as accepted:
  - Good, or a better re-marked entry → 0012
  - Evolution pen → 0014, linked
  - Exit K → 0013
  - Source tag, opt-in button

## Mockup v3 to-do (ZPJ asked; NOT started — ZPJ went to sleep after an all-nighter)
File: `e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/template.html` (then rerun `make_mockup.py`).
1. Remove Line / Level / Box: the `TOOLS` + `drawingSvg` code, and the pointer handlers for them.
2. Add the MA pen on the micro chart:
   - Press near an MA line to pick that MA; drag to set start/end bars.
   - Roles 1 trend / 2 S, which must end ≤ the entry bar (workbench rule); 4 evolution, which must start ≥ the entry bar and only after reveal.
   - Draw a thick, translucent highlight along the MA in the role colour.
3. 3 回调结束点: click a bar ≤ the entry. 5 离场K线: click a bar after the entry, after reveal.
4. Side panel:
   - A marks list (role, MA, bars, note box, delete).
   - A filing preview with checkboxes for 0012 / 0014 / 0013 and the reason when one is disabled (e.g. "Bad and no better entry → stays as a negative").
   - A "File" button; the mock only shows a message.
5. Q/W/E for labels, R for re-mark entry. Remove the red hindsight warnings from the UI; keep the after-reveal flag in data only.
6. Re-run the Node checks and the run-42 simulator cross-check (scripts in the session scratchpad; rewrite them if gone).

## Round 5 decisions (ZPJ 2026-11-07): filing
- **Nothing goes into 0012 by default.** The entry sample has no pre-selected strategy; ZPJ chooses and clicks.
- Evolution pen → STR-V2-0014, linked to the entry ✅
- Exit K → target preset to STR-V2-0013, but it is only filed when ZPJ clicks ✅
- Bad with no better entry → no strategy; it stays in Model Review as a negative ✅
- Every filed sample carries the `source: model_review` tag ✅
- ZPJ re-confirmed: **discussion only, no workbench building**. Only the mockup file changes.

## Mockup v3 built (2026-11-07)
`e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/model_review_mockup.html` (rebuilt from `template.html` + `make_mockup.py`; details in that README).
- Removed: Line / Level / Box.
- Workbench pens: 1 trend, 2 S, 3 pullback end, 4 evolution (after judging), 5 exit K (after judging). Each stroke has its own note.
- Keys: Q/W/E label, R re-mark entry, S file, U / ⌘Z undo.
- A filing panel with the defaults above.
- Checks:
  - A Node fake-DOM test (scratchpad `check_mockup_v3.cjs`) passed: pens and keys, MA picked under the pointer, entry/evolution clipping, filing defaults, 0012 never filed unless chosen, undo.
  - The run 42 simulator cross-check is still identical on 10 trades. No external URLs.
- `research-ui/` was not touched in this round.

## Next step
ZPJ opens mockup v3 → more style changes, or Claude writes the final build plan (pack format + page + filing API). Still no workbench building until ZPJ says go. (MA pen + note, opt-in filing of Good cards with a source tag, wait & step mode) → Claude puts them into mockup v3.
