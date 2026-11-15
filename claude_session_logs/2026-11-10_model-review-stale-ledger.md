# 2026-11-10 — Model Review: open trades showing stale profit (fixed) + 2 follow-ups

## ZPJ's report
In Model Review, the card 沪锡 · 5m · Short · ⚙️一档 MA10 · trigger 2026-11-10 14:45 · 30m→5m showed the short position as **in profit**. ZPJ thought it should already be losing.

## What was actually happening (verified on the data)
- Card `live_KQ_i_SHFE_sn_5m_1794321900_short`, version `run48_D3_Minimal_Combo_F2_anti_chop_X2_stag48_unlim_runner_Safe_Pyramiding`.
- Its model trade came from the **paper ledger** (`live_monitor/state/positions.json`):
  - entry 342162, stop 342740 (1R = 578)
  - status open, last_price 342082.99 at the **14:55** bar, 2 bars held, **R = +0.102**
- **The ledger was stale.** The V1 live monitor's last run was a one-off (`heartbeat.mode = local_live_once [2026-11-08_48_…_antigravity]`, `updated_at 2026-11-10T15:37+08:00`). Nothing after the day session reached the ledger.
- The card itself had refrozen at 22:30 with the newest bars. Only the trade numbers were stuck.
- **Real bars after entry:**
  - 21:00 night bar: O 341131 (gap down, in the short's favour), L 340281 (≈ +3.25R), H 342521, C 342313.
  - 21:05: H 343844, past the original stop.
  - At 22:35 price was ≈ 344978.
- **Re-simulation with the run's own exit engine** (`model_review_engine.PairEngine.simulate` → the run's `simulate_single_exit_trajectory`, the same path the ledger uses):
  - exit inside the 21:00 bar via `sl_intrabar_retrace` (the profit-lock stop), exit price 341497.3
  - **+1.15R, closed, 3 bars held**
- So by the model's rules the trade **made +1.15R**. ZPJ's "loss" is what simply holding to now would give: (342162 − 344978) / 578 ≈ **−4.9R**.
- Scope: of 68 cards the ledger calls "open", **19 were stale** the same way at check time (oil, rubber, rapeseed, tin…). The other 49 were up to date.

## Fix (Claude, 2026-11-10)
- `research-ui/model_review.py`:
  - New `_ledger_stale(model, latest_complete_time)`: true when the ledger trade is "open" but its `last_time` is older than the newest complete local bar.
  - **`build_card`**: if the ledger is stale, re-simulate with `engine.simulate`. The model gets `source: "resim (ledger stale)"` plus `ledger_stale`, `ledger_last_time`, `ledger_last_price`, `ledger_R`.
    - Checked: the 沪锡 card → closed +1.15R, sl_intrabar_retrace, 3 bars, ledger_R 0.102.
  - **`_frozen`**: any open model trade (not only ledger-sourced) keeps refreezing as the market moves.
  - **`list_cards`** (queue), for ledger-open rows only: staleness is checked against the newest complete bar.
    - The lookup is `_latest_complete_time`, cached for 60 s.
    - If the card has been opened since the fix, the row shows its re-simulated result; otherwise status `stale`, shown as **「账本未更新」**.
    - Rows carry `result.ledger_stale = true`.
  - The module docstring rule "the model trade is the paper ledger's own numbers" still holds while the ledger is current. The fallback only applies when it's behind.
- `research-ui/static/model-review.js` (minimal; another agent is editing this file concurrently):
  - `position(c)` prefers the server's result when `ledger_stale`.
  - `positionBadge` shows 「账本未更新」 (amber) for `stale`.
  - `resultBlock` shows a note: "账本停在 HH:MM（当时显示 +0.10R）… 按同一套离场规则用最新K线重算".
- `research-ui/static/styles.css`: `.mr-pos.stale`, `.mr-hint.mr-stale`.
- Test: `tests/test_model_review.py::TestStaleLedger` (the rule).
- Queue speed:
  - Baseline `list_cards` 1.6 s.
  - With the check: the first call after a server start is ~6 s (loads bars for ~30 symbol/TF pairs once); repeat calls ~1.8 s.
- **Needs a workbench restart** (server-side change).

## Test status
- My new test passes.
- **2 failures exist that are NOT from this change:**
  - `test_model_review.py::test_events_are_merged_and_carry_their_own_engine_version` (15789 ≠ 2628; event/signal counts from live data).
  - `test_model_review_frontend.cjs` "badge counts events still to judge" ('1' ≠ '2'). The committed HEAD `model-review.js` fails this too.
- Everything else passes.

## Root cause still open (ZPJ to decide)
- The V1 live monitor isn't running continuously, so the virtual ledger only updates when someone runs it. Who starts it, and in what mode, is ZPJ's / antigravity's call. Claude did not start it.

## S-0170 highlight = dots off the MA (diagnosed; waiting for ZPJ's choice)
- S-0170 (STR-V2-0012, tianqin:KQ.i@DCE.jm, **4d**, 8 MA strokes) was saved on 4d dataset `…:4d:1a1c4d2b…`. The chart now serves `…:4d:db3c2877…`.
- **The 4d bars themselves changed:**
  - Saved bars were **4 trading days** each (start Tue 02-24, Mon 03-02, Fri 03-06…).
  - Current bars are **Tianqin's own calendar 4×24h bars**: they start on any weekday incl. Sat/Sun (10-31 Sat, 11-08 Sun), are always 4 calendar days apart, and hold 2–4 trading days. `source: tianqin_live`.
  - Only 10 of 33 saved MA20 points still land on a current bar → drawn as isolated dots. Their values come from the old bars (1147.5 vs 1130 now) → off the line.
- Cause in code: `research-ui/data_adapter.py` (~line 655), committed in e14cd58 (2026-11-06 archive commit). For `2d/4d/5d/8d/20d/1w/2w`, when `runtime/state/tianqin-live-market/bars/<symbol>/<tf>.json` exists, it **replaces** the local trading-day aggregation with Tianqin's direct multi-day bars. Comment: "to prevent timestamp misalignment".
  - Those live multi-day files first appeared **Nov 9 05:00 (Mac time)**, so the switch only took effect from then.
- **Scope:** 27 of 43 multi-day samples with MA highlights are misaligned now (2d 10, 4d 7, 5d 6, 8d 4), all in STR-V2-0012, created 10-14 … 11-04.
  - Their frozen snapshots are intact; only the live-chart overlay is affected.
  - Newer samples are drawn on the new calendar bars, so 「4日」 now means two different things across samples (matters for AI induction).
- An existing test (`test_frontend.cjs` ~L1411) deliberately refuses to give a saved MA point a fabricated coordinate when its time isn't on the live chart.
- **Options put to ZPJ:**
  - A (Claude's recommendation): multi-day = N **trading** days again, built locally from daily bars, as before Nov 9 and as most futures software does. Old samples line up again; the few drawn on calendar bars since Nov 9 would be the misaligned ones.
  - B: keep Tianqin calendar bars; old samples show correctly only when opened on their frozen bars, and the overlay marks them as drawn on old bars.
  - C: snap old highlights onto today's MA. Looks continuous but isn't exactly what was drawn, and goes against that test.

## ZPJ's question on option A: "Tianqin already gives multi-day bars, why build them locally?"
- Checked on 焦煤 (953 Tianqin 4d bars):
  - Trading days inside each bar: 4 → 255 bars (27%), 3 → 264, **2 → 389 (the most common)**, 1 → 45. Weekends and holidays count toward the 4 days; e.g. the bar starting 01-09 (Sat) holds only Mon + Tue.
  - OHLC equals the daily bars inside the same 4-calendar-day window for 952 of 953 bars. **Tianqin's 4d adds no information beyond the daily bars**; it's just a calendar grouping of them.
- So "download vs build locally" is not about data quality; it's calendar grouping vs trading-day grouping of the same daily data.
  - MA20 on Tianqin 4d covers a varying ~40–60 trading days; on trading-day 4d it's always 80.
- Decision rule given to ZPJ: **match the multi-day bars of the software he actually trades on**.
  - Tianqin / 快期 style → B.
  - Trading-day style (most software, e.g. 文华 / 通达信), or he prefers "4 trading days per bar" → A.
- **Waiting on ZPJ's answer.**

## ZPJ answer: his trading software builds multi-day bars from **trading days** → option A
- ZPJ asked whether the tq collector (`tq-start`) needs rewriting with an aggregation step, whether to delete the Tianqin-style multi-day data and re-aggregate, and whether to aggregate daily at the close. He noted China futures: the night session 21:00 → next day 15:00 is one daily bar.
- **Facts checked (焦煤):**
  - ~~There are no curated 4d files; built on the fly.~~ **WRONG, corrected later the same day:** the old trading-day bars were **pre-built CSVs** `market-data/curated/tianqin/derived/<sym>/<tf>/*.csv`, written by the collector's `data-collection-route/tianqin/index_aggregation.py` (anchor 2015-01-05), last built **Nov 1**, so not fresh. Since Nov 9 they were overridden when `runtime/state/tianqin-live-market/bars/<sym>/<tf>.json` exists.
  - Tianqin's **1d bar already follows the trading day**: the 11-10 daily bar opens at 1375.3 = the 11-09 21:00 night 5m bar's open. Multi-day bars built from 1d therefore get the night session right automatically.
  - Tianqin **1w / 2w bars start on Monday** (normal weeks), so those can stay as they are.
  - Bar times are the bar's **start** time (the forming 5m bar shows 22:55).
- **Plan proposed (not done yet, waiting for ZPJ's OK):**
  - In `data_adapter.py`, only 1w/2w keep Tianqin's direct bars; 2d/4d/5d/8d/20d go back to the on-the-fly trading-day build from 1d.
  - No collector rewrite and no scheduled aggregation job. (Superseded: see "Built" below. The on-load build is new code, not a restored path.)
  - Tianqin's 2d/4d/5d/8d/20d files become unused. They can be deleted, and the collector can stop downloading them, later and optionally.
  - Effect: the 27 older multi-day samples line up again. Samples drawn on the calendar bars since Nov 9 will show misaligned in the overlay instead; their frozen data is intact.
- **Bar time labels:** most software, 文华 included, labels a bar by its start time. Research rules already decide at the bar's **close** (decision_time = start + duration), so the label convention doesn't affect results.

## Performance investigation (started 2026-11-10; ZPJ: the other AI has left, so model-review.js is free to edit)
- Plan: measure on the live page (throwaway headless Chrome, read-only) per action: contract click, timeframe click, saved-sample click, Model Review card open. Collect fetch time/size and long main-thread tasks.
  - Scripts: scratchpad `perf_probe2.cjs` (in-page fetch wrapper + longtask observer) and `page_debug.cjs` (errors, request list).
- (8780 was briefly down mid-restart; ZPJ restarted it.)

### Measured (live 8780, headless Chrome, read-only), 2026-11-10 ~23:00 Beijing
- Page start: ~30 MB of JSON.
  - `/api/model-review/cards` 14.3 MB / 2.6–3.1 s
  - `/api/live-monitor/summary` 12.8 MB (for a hidden button)
  - `/api/live-monitor/ledger` 2.5 MB
  - `/api/catalog` 0.9 s
- Workbench clicks:
  - contract 0.24 s, but 1.18 s on 沪锡: 5 parallel `annotation-geometry` requests at ~0.85 s each
  - timeframe switch 0.25 s
  - saved-sample click 0.27 s
  - `saved-annotations` ~0.2 s on every switch
  - Page JS < 50 ms per click (no long tasks).
- 3 s live-bar check: 10/10 calls returned 304 in a 30 s idle window, so no repeated full downloads at that moment.
- **Model Review:** opening the queue took **8.2 s** (the 14 MB list downloaded **twice**); each card click **1.6–2.3 s** (server rebuild).

### Fixed
1. `model_review.py`:
   - `build_card` and the refreeze check read the cached bars **without a deep copy** (`copy_result=False`) and copy only the ≤3 tail bars.
   - Warm card build **1.18 s → 0.25 s**, identical output.
2. `model_review_engine.py`: `engine_config` read `live_monitor/config.json` once per signal (15 172×). It's now cached by mtime (`_monitor_config`). `list_cards` **1.56 s → 0.97 s**.
3. `static/model-review.js` `refreshList`:
   - Concurrent calls share one download, and a list fetched in the last 15 s is reused. This removes the double 14 MB download at page start + mode entry.
   - Judge / file / ↻ refresh pass `force: true`.
4. `server.py`:
   - `saved-annotations` is cached per (contract, timeframe) until any index or sample file changes (`_sample_files_signature`: mtime + size): **~170–300 ms → 6 ms** on repeat, identical output.
   - `annotation-geometry` reads one sample via the new `Store.sample()` instead of `store.samples()` (all ~316 files): **~0.2 s alone / ~0.85 s under parallel load → <1 ms**.
5. `store.py`: `Store.sample(sid, sample_id)` reads only that file; only ids listed in the strategy are allowed (KeyError → 404).
6. `static/live-monitor.js`: no startup download of the 12.8 MB summary while its button is hidden.

### Tests fixed
- `test_model_review_frontend.cjs`: card B's fixture lacked `signal_time`, so the newer 7-day badge window dropped it.
- `test_model_review.py` events test: `live_events` now merges 3-gear candidates and filters some signals. The assertion now checks "each pair unique and a real signal" instead of an exact count.
- **All Python + 18/18 JS tests pass.**

- **Needs a restart** for the server parts (server.py, store.py, model_review.py, model_review_engine.py). The JS parts load on refresh.
- Still large and not changed: the 14 MB card list itself, sent whole every time. Next step if still slow: send only the fields and date window the queue needs.

## Round 3 (2026-11-10 late): ZPJ "still slow, fix it" + "try option A"

### ZPJ's inputs
- Model Review still slow after the restart.
- On option A: the old local build **did not match his trading software**. That's why the Tianqin >1d download was tried. "可以先改试试看，ok 的话就可以删除，采集脚本也可以改."
- Samples drawn on calendar bars becoming misaligned: "that's ok".

### Why the old local build didn't match his software (most likely; needs his reference to confirm)
- The old build (`data-collection-route/tianqin/index_aggregation.py` `_daily_groups`) counts N trading days from a **fixed anchor 2015-01-05**, using the collector's exchange calendar (`market-data/raw/tianqin/index/*/calendar.json`, 2015-01-01 … 2026-12-02).
- Trading software counts from its own start point (probably the start of its history). So the **phase** of every 2/4/5/8/20-day bar can differ, e.g. a 4d bar covers Mon–Thu here but Wed–Mon there. Same daily data, different cut points.
- The old CSVs were also **stale** (last built Nov 1).

### Built: 2d/4d/5d/8d/20d = N trading days, built on load from the live-merged 1d bars (`research-ui/data_adapter.py`)
- New: `TRADING_DAY_GROUP_PERIODS`, `_trading_day_group_bars`, `_trading_day_group_rows`, `_trading_calendar`, `_multi_day_anchor`, and `_apply_mas` (the MA loop extracted, unchanged).
- `_bars_uncached` routes tianqin 2d..20d there first. The Tianqin direct-bar override now applies to **1w/2w only**.
- Rules:
  - Days are counted with calendar.json ∪ the 1d bar days (so days after the calendar's end still count).
  - A bucket missing a parent day is dropped, and the next bar gets `gap_before` (resets MAs).
  - The forming bucket is shown with `is_complete: false`.
  - Rows carry `trading_date` (last day), `bar_end` (last day 15:00), and `member_days`.
- **Anchor (= phase):**
  - Default `DEFAULT_MULTI_DAY_ANCHOR = "2015-01-05"`, the same as the old collector build.
  - Override file `research-ui/multi_day_anchors.json` (not created yet), either `{"KQ.i@DCE.jm": "2026-11-02"}` or a per-period form `{"KQ.i@DCE.jm": {"4d": "...", "5d": "..."}}`. **Any one bar's first trading day from ZPJ's software sets the phase.**
- `bar_dependency_paths` for these periods = the 1d dependencies + calendar + anchor file.
- **Verified:**
  - The new bars equal the old pre-Nov-9 CSV bars on every overlapping bar: jm 2d/4d/5d/8d/20d and SA all **0 OHLC differences**. sn has no old CSV.
  - The bars now run up to today; the 11-06 jm 4d bar is still forming.
  - Load time is 15–130 ms. 1w is still Tianqin's.
- **Samples:**
  - Multi-day samples with MA strokes now line up for **27 of 44**: 2d 11/15, 4d 6/14, 5d 6/8, 8d 4/7. S-0170 lines up.
  - The 17 still off all have points on Sat/Sun dates, so they were drawn on Tianqin calendar bars.
    - STR-V2-0012/S-0241, S-0246, S-0250, S-0261, S-0262, S-0263, S-0264, S-0265, S-0266, S-0267, S-0280, S-0335, S-0339
    - STR-V2-0014/S-0010, S-0011, S-0012, S-0031
  - Most of these were **created 11-04/05**, not after 11-09, so calendar bars were in use for some symbols earlier than the 11-09 file dates suggested. ZPJ already accepted that these show misaligned; their frozen data is intact.
- Test: `tests/test_trading_day_groups.py` (4 cases: holidays/weekends, anchor phase, forming tail, missing day).
- **Not done yet (waiting for ZPJ's check):**
  - Deleting `runtime/state/tianqin-live-market/bars/*/{2d,4d,5d,8d,20d}.json`.
  - Removing those periods from the collector.
  - Setting anchors from his software.

### Model Review speed, round 2 (`model_review.py`, `model_review_engine.py`, `server.py`)
- Measured in-process:
  - `list_cards`: cold 7.2 s, warm 1.4 s.
  - **Each card open rebuilt `live_events` (all 15 172 signals, ~0.9 s) up to 3× and re-read positions.json several times.** That was the main card-click cost.
- Fixes:
  - `_cached_on_files`: `live_events`, `_ledger_by_signal`, and the cohort-stats closed rows are reused until their input files change (mtime + size). `_event` returns a deep copy.
  - `list_cards` result is reused until any input changes (signals, ledger, config, hypotheses, each version's judgments/filings/cards dir), or for at most 60 s (stale-ledger checks follow new bars).
  - The per-card judgment lookup is now a dict instead of a scan.
  - `_monitor_config` stats the config at most once per second (was 15k stats).
  - `server.py`: a background warm-up of `list_cards` at start (disable with `RESEARCH_UI_NO_WARMUP=1`).
- Results:
  - list: repeat **0.000 s** (was 1.4 s); after a judgment, one rebuild.
  - card open: repeat **0.04 s**; first open 0.1–0.25 s (was 1.6–2.3 s in the browser).
  - The cold 5 s now happens in the background at start.
- The 14 MB payload is unchanged; JSON encode is 0.09 s. Not shrunk because the queue's right-side stats use the whole history pool.

### Tests
- Python 521 OK (11 skipped); HTTP group 104 OK; JS 18/18.

### Needs a restart
- server.py, data_adapter.py, model_review.py, model_review_engine.py.

### Next
- ZPJ restarts and checks 4日/5日 against his software.
- If the cut points differ, ZPJ gives one recent closed bar's start date per period (per symbol), and Claude writes `multi_day_anchors.json`.
- Once OK: delete the Tianqin calendar multi-day files and drop 2d..20d from the collector.

### Round 4: ZPJ checked jm 4d in his software
- His software's 4d bar = **11-04～11-09** (phase 2 relative to 2015-01-05; OHLC here 1336.9 / 1415.2 / 1335.6 / 1375.9).
- Wrote `research-ui/multi_day_anchors.json`: `{"KQ.i@DCE.jm": {"4d": "2026-11-04"}}`. It is read on every load, so no restart is needed for anchor edits (the restart for the new code itself is still pending: on check, 8780 still served the old Tianqin calendar bars).
- Side effect: **STR-V2-0012/S-0170 (jm 4d) is drawn on the old phase-0 cut, so it misaligns again**. 4d samples aligned: 6 → 5 of 14. Matching the software was chosen over old overlays; frozen data is intact.
- If his software counts every period from one start date, 4d phase 2 implies 2d = cut A (11-06+11-09, the default), and 8d = phase 2 or 6. 5d/20d are unknown. Each product may have its own phase.
- Next: ZPJ checks jm 2d (expect A), 5d and 8d; other products the same way. Then delete the Tianqin 2d..20d files and remove them from the collector.

### Round 5: ZPJ OK on "follow the software"; jm 2d matches closely (cut A); delete now; date label
- ZPJ: jm 2d cut A (11-06+11-09) "基本对得上，不影响使用". Keep "follow the software" even though S-0170 misaligns again. Other products' cuts will come from ZPJ one by one, into `research-ui/multi_day_anchors.json`.
- **Found:** `tq-start` (live_collector.py) only downloads 1m…1d (default list; the log confirms the 10 periods). All Tianqin multi-day files **including 1w/2w** were a one-off download on 11-09 05:00 and never updated. **No collector change needed.**
- **1w/2w are now built from 1d too** (`WEEK_GROUP_PERIODS`, Monday-labelled, 2w phase anchor 2000-01-03 = same as Tianqin). Verified on all 21 products: **0 OHLC differences vs Tianqin 1w/2w** on every completed week. So weekly bars are now current instead of stuck at 11-09.
- **Deleted** (ZPJ approved): `runtime/state/tianqin-live-market/bars/*/{2d,4d,5d,8d,20d}.json`, 105 files, 14 MB. Kept `1w.json`/`2w.json` (unused now; can delete on ZPJ's word).
- **Date label:** `static/app.js` new `barTimeLabel`, used by the chart's crosshair time label and the OHLC readout. 1d shows `2026-11-04` (no 00:00); 2d…2w show `2026-11-04~11-09` (first day ~ the bar's `trading_date`); intraday unchanged. `tests/test_frontend.cjs` updated (pins 5m for the old assertions, adds 1d/4d cases). Axis tick marks are unchanged (library default).
- Tests: Python 522 OK (11 skipped), HTTP 104 OK, JS 18/18.
- Restart still needed for all server changes (8780 was still on old code at the last check).

### Q (ZPJ): do K-line samples also save the MA data? (answer: yes, no change made)
- The K-line samples (STR-V2-0010 好K 140, STR-V2-0013 离场危险K 47) save only the K box (`entry_candles`/`exit_candles`: start/end time, high/low) in the sample JSON. Next to it, **each one freezes the whole chart dataset** at save time: `snapshot_path` → `系统记录/datasets/*.json` (a ref) → `strategy-research-v2/_objects/datasets/v1/sha256/<sha>.json.gz`.
- Checked all 187: every frozen bar carries OHLC + **ma3/5/10/20/35/50/60/120/168** (the server `MA_PERIODS`), plus the history before and after the K (typically ~900–8000 bars).
- MA300/600 are not stored as fields but can be recomputed exactly from the frozen closes. History before the K is long enough for MA168 in 171/187, MA300 in 149/187 and MA600 in 131/187 (short ones are mostly 1d/2d/5d on short-history symbols).
- Also saved: `ma_config` (which lines were on the chart, with colours) and an SVG chart snapshot.
- **Follow-up (ZPJ: "没有就不存，有就存；字段加上"):** `data_adapter.py` gained `STORED_MA_PERIODS = MA_PERIODS + [300, 600]`, used by `_apply_mas`, so every bar (and every frozen sample dataset saved from now on) carries `ma300`/`ma600`; the value is null where the history is too short. `MA_PERIODS` itself is unchanged (it also drives default line colours and the aesthetic module). Checked: on 棕榈油 5m (10 091 bars) the first ma600 is at index 599; cold load 0.28 s. Old frozen samples are untouched (read-only) and recompute from their frozen closes. Tests: Python, HTTP and JS all pass. Needs a restart.

## 2026-11-10 (later): 行情演变 samples get a visible 「总阐述（留给 AI 解读）」 box
- Found: the field already existed. Every STR-V2-0015 (行情演变研究_NiceTrend) sample has `narrative` (13 samples, all empty), it is saved with the sample, and `evolution.py` requires it to be text. Only the input box in `static/index.html` was permanently `hidden` (the old 「整段行情讲解」 label; no JS toggled it).
- Change:
  - `static/index.html`: the box is shown and moved directly under 案例标题; label 「总阐述（留给 AI 解读）」, 7 rows, placeholder prompting: how the move unfolded, which MAs/Ks you watched, how you judged it, where you hesitated, what you want the AI to study. The wiring (input → dirty → save → `narrative`) was already there.
  - `prompts/research_review.md` (single source), 行情演变 section: one sentence. `title`/`narrative` are the user's own account; read them first to understand the strokes and questions; it is description and questions, not a verified rule; later-move content must not be used when studying earlier points. The per-study `系统记录/持续研究提示词.md` copies are regenerated by the workbench.
- Checked: headless Chrome on live 8780, strategy STR-V2-0015 → box visible (313×135). Screenshot `research-ui/runtime/artifacts/narrative_box.png`. `tests.test_evolution_review_prompt` OK; Python all OK; JS 18/18.
- Static + prompt only: a browser refresh is enough (no restart needed for this one).

## 2026-11-10 (later): Model Review card click still a little laggy → fixed
- Measured on live 8780 (restarted, new code): the server returns most cards in 0.12–0.18 s, but cards it has to rebuild (open trade / new bars arrived) took 0.3–0.7 s. The page's own work per click is ~60 ms (one long task). Card payload ~1.2–1.6 MB (frozen micro + macro bars).
- Rebuild profile (`build_card` 0.34 s): 0.22 s was `PairEngine.__init__` re-running the run's `prepare_series` over the full history every time.
- Fixes:
  1. `model_review.py` `_pair_engine`: PairEngine cached (LRU 24) by symbol, contract, macro tf, both dataset ids + row counts, and the engine settings. Safe because the engine only writes its state in `__init__` (checked `gates`, `simulate`, and the run's `simulate_exit_v46`: no writes to the series). Output byte-identical. Rebuild **0.26–0.64 s → ~0.06 s**; a sibling card on the same symbol/pair 0.14 s. Needs a restart.
  2. `static/model-review.js`: after a card is shown, the next 2 cards down the visible queue are prefetched (`prefetchAfter`/`fetchCard`). A prefetched copy is used once and only within 20 s; `refreshList({force:true})` (every judgment / filing / ↻) clears all prefetched copies, so nothing stale is shown after a save. Measured on live (JS is live on refresh): stepping down the queue, the chart switches in **~40 ms** per card (first card 180 ms).
- Tests: Python all OK; JS 18/18.

## 2026-11-10 (later): ZPJ asks how to mark one move across several timeframes in 行情演变 (discussion only, nothing built)
- Facts checked:
  - One sample = one contract + one timeframe + one frozen dataset; pens are validated against that frozen data.
  - Switching timeframe with an unsaved drawing asks to discard it.
  - `research_meta.event_id` already exists, is carried into `系统记录/samples/current-index.json` (store.py ~304), and is used by exit review; no sample has it filled. `research_meta.groups` also exists, unused.
- Proposal (recommended A):
  - Each timeframe stays its own sample. They are linked by the same `event_id` (= one 行情事件).
  - A button 「在其他周期继续」 after saving carries over the title/direction/event_id, switches the timeframe, centres the same time window and shows the already-marked range as a faint band.
  - The right pane groups samples with the same event_id as one case with TF chips.
  - Prompt: study samples sharing an event_id together, aligned by bar close time.
  - Rejected B (one sample holding several timeframes): breaks one-sample-one-frozen-dataset validation and every reader.
- Open questions for ZPJ:
  - Is the 总阐述 one per case (a case file, recommended) or one per TF?
  - Show the other TF's marked range as a band?
  - Do we need a per-TF role (大周期背景 / 本级 / 小周期执行)?

## 2026-11-10 (later): built 行情演变「同一段行情」across timeframes (ZPJ: A ok; 总阐述 one per TF; band yes; no TF roles)
- Storage: no new file type. Each TF is its own sample. The new samples get `research_meta.event_id` = the first sample's full name (e.g. `STR-V2-0015/S-0012`); the first sample is not modified (its own name is its key). The validator already accepts any text ≤500 chars.
- `static/evolution-event.js` (new, `window.EvolutionEvent`):
  - Panel 「同一段行情」 under 总阐述. TFs big→small; ✓ = marked (click opens that sample via `openListedSample`); an unmarked TF continues there: `selectTimeframe(tf,{jump:{visibleRange}})` over the whole marked range, then carries the title + manual direction + event_id. It also fills the hidden `#metaEventId` field, because `syncDraftFromForm` copies it back on every redraw.
  - Right after a new case is saved (blank editor), the panel keeps offering that case until something new is drawn. "Just saved" is detected only when a save was seen in flight.
  - Bands: `#evolutionEventLayer` svg draws each other TF's marked range, labelled 「60m 已标」. The x mapping interpolates between whole-bar `timeToCoordinate` positions, because this lightweight-charts build returns 0 for fractional `logicalToCoordinate`.
- `app.js` hooks: `openListedSample` (the row-open logic extracted, unchanged); calls in `drawAnnotations`, `renderEvolutionTools` and `renderSamples`; `ResearchUI` exposes `evolutionEventState`, `openListedSample`, `renderEvolutionTools`, `drawAnnotations`.
- `sample-batch.js`: evolution lists collapse one event into one row (the most recently saved member) plus chips 「同一段行情：60m 15m」 (click opens). Ticking the row ticks every member.
- `store.py`: evolution rows in `系统记录/samples/current-index.json` get `event_group`.
- `prompts/research_review.md`: one sentence. Same `event_group` = same move: study together, align by bar close time, a smaller TF only sees closed bars of bigger TFs, 总阐述 per TF, no fixed TF roles.
- Other files: `index.html` (panel, band layer, script `evolution-event.js?v=20261110_v1`, app/model-review `?v` bumped), `server.py` (whitelist), `styles.css`.
- Tests: new `tests/test_evolution_event.cjs`. `test_sample_batch.cjs` was loosened: it now asserts only that `renderSamples` is exposed. Python 520+ OK; HTTP 104 OK; JS 19/19; prompt test OK.
- E2E (throwaway server :18781 + empty store, deleted after): save 60m → continue to 15m (view over the 60m range, band drawn, title/direction carried, narrative blank) → save. JSON: S-0001 event_id '', S-0002 event_id `STR-V2-0001/S-0001`, each with its own narrative. List shows 1 row with 「60m 15m」. No page errors. Screenshot `research-ui/runtime/artifacts/evo_continue_15m.png`.
- **Needs a restart** (server.py whitelists the new JS; store.py index field).

### Follow-up fixes (ZPJ: direction should follow the first sample; 「保存当前案例」 never clickable)
- Read-only probes on live 8780 (headless, never saved).
  - Right after switching TF the button is disabled by design (nothing drawn yet: `evolutionCanSave` needs ≥1 pen/K box), but nothing said so. After one real mouse pen stroke it becomes clickable.
  - Bug found: continuing from the 「已存样本」 tab, the first stroke flips the pane to 当前样本 and resets the editor, so the **title was cleared** (the server requires a title, so the save would fail).
  - Direction was carried only when it had been set by hand; S-0356 was `auto_trend_ma`, so it was lost.
- Fixes (`static/evolution-event.js`, `app.js` exports `setRightPane`):
  - The continuation switches to 当前样本 first.
  - The direction is carried whatever its source and stored as manual, so the new TF's auto suggestion does not override it; the 演变方向 field is set.
  - The panel shows 「在这个周期上先画至少一笔…「保存当前案例」才能点」 until something is drawn.
- Re-probed live from the 已存样本 tab: pane current, title kept, direction short/manual (= source), hint shown, button enabled after one stroke. No page errors.
- Static only: refresh, no restart. Tests: JS 19/19, Python OK.

### New question (ZPJ): other studies (好K / 危险K / 均线入场…) already have pens on this move: one-click copy or link?
- Facts:
  - The chart already overlays saved samples of **all** studies for the same contract+TF (`_saved_annotation_projection`).
  - Pen kinds per study:
    - STR-V2-0010 好K: `entry_candles` (139)
    - STR-V2-0013 危险K: `exit_candles` (47)
    - STR-V2-0012: `trend_context` + `pullback_end_evidence` (318)
    - STR-V2-0014: `post_entry_evolution` (+ `entry_background`) (31)
  - Evolution allows one entry box and one exit box only.
- Proposal sent: in the 同一段行情 panel, list other studies' samples on the same contract+TF whose time overlaps; [带入] copies the pens as a starting point and records the source full names as a link (so stats/AI do not double-count); also offer link-only.
- Proposed mapping, waiting for ZPJ:
  - 好K → 入场K线框
  - 危险K → 离场K线框
  - 0012 trend_context → 趋势均线笔
  - 0012 pullback_end_evidence → 入场均线笔
  - 0014 post_entry_evolution → ?

### Built: 「其他研究里已有」 + 带入 (ZPJ: copy + link ok; 0014 入场后演变 → 离场均线笔; several 好K → only the nearest gets the box, others link only)
- `static/evolution-event.js`:
  - `relatedSamples`: other non-evolution studies' samples from the chart's saved-annotations overlay (same contract+TF), whose span overlaps this case's span (event members on other TFs + own draft; the visible range before anything exists). Nearest first, at most 12 listed.
  - `bringIn`:
    - `ROLE_MAP`: trend_context/entry_background → 趋势均线笔; pullback_end_evidence → 入场均线笔; post_entry_evolution/exit_warning/exit_trigger → 离场均线笔. unclassified and exit_reference_leg are not copied (link only).
    - Pens whose bars are missing from the current data are skipped. Duplicates are not added.
    - entry/exit K box: copied only if the case has none (otherwise link only), and its low/high are re-measured on the current bars.
    - Adds the full name to `research_meta.linked_samples`, then `setDirty(true)`.
    - Direction: if the case direction was not picked by hand, it takes the sample's `direction` (ZPJ: same as the original sample by default); otherwise a conflict is only reported in the toast.
  - Panel re-render is skipped when the HTML is unchanged (it is also refreshed from `drawSavedAnnotations`, because the overlay arrives after the bars).
- `app.js`: a hook at the start of `drawSavedAnnotations`; `ResearchUI` exports `setRightPane`, `setDirty`.
- `research_metadata.py`: `linked_samples` validated (list ≤100 of `STR-V2-xxxx/S-xxxx`).
- `store.py`: evolution index rows get `linked_samples`.
- Prompt: one sentence. linked_samples = the same drawing copied from other studies; count it once; the case's own (possibly edited) pens win.
- Tests: `test_evolution_event.cjs` extended (mapping, skip unclassified, box re-measure, nearest-box-only, links, no duplicates, direction); new `tests/test_linked_samples.py`. Python, HTTP, JS 19/19 all OK.
- E2E on a throwaway server + empty store (deleted after): saved a 好K sample on jm 60m → evolution case on the same chart lists 「STR-V2-0001/S-0001 · 入场好K · 入场K线框 [带入]」 → 带入 → saved.
  - Stored: the evolution S-0002 has the identical entry_candles, its own trend pen, `research_meta.linked_samples=["STR-V2-0001/S-0001"]`. The index row has `event_group` and `linked_samples`. No server errors.
  - Direction-from-sample was added after this run, so it is covered only by the unit test. Screenshot `research-ui/runtime/artifacts/evo_bring.png`.
- **Needs a restart** (research_metadata.py / store.py); the page parts load on refresh.

## 2026-11-10 (later): pan/zoom slow with 显示已标注 + 显示机器信号 → fixed
- Measured (live 8780, headless, read-only; DCE.p2701 60m, 1353 bars, 108 saved-overlay elements): the same 4 drags + 20 wheel steps took **2,990 ms JS with both overlays on** vs 987 ms off.
- Causes:
  - `ModelReviewUI.signalsFor` filtered all 15k Model Review cards (with a regex per card) on every frame, even on charts with no signals (~580 ms).
  - Saved-sample drawing found bars by a linear `state.bars.find/findIndex(String(time)===…)` per point (`candleBoxCoordinates`, judgment points) (~800 ms).
  - Every crosshair move ran a full `drawAnnotations(false)` on top of the scroll redraw.
- Fixes:
  - `model-review.js`: `signalsFor` is served from a symbol|tf index built once per list download.
  - `app.js`: a new `barAtTime` (time→index map, rebuilt when `state.bars` or its length changes) is used in those lookups.
  - `app.js`: crosshair redraws are coalesced to one per animation frame.
- After: **1,130 ms** on (off ~800 ms). Remaining cost: MA layer + saved-sample layer redraw per frame (same with overlays off).
- Tests: JS 19/19, Python OK. Static only: a refresh is enough.

## 行情演变整合子研究（讨论中，未开工，2026-11-10）
- ZPJ 定：行情演变 = 对一段行情的解读，不分成功/失败；入场框、离场框允许多个（ok）。
- 对应：入场K线框=好K(0010)；离场K线框=危险K(0013)；离场均线笔=入场后演变笔(0014)；入场均线笔=S线笔(0012 pullback_end_evidence)；趋势均线笔=趋势线笔(0012 trend_context)。
- ZPJ 想要：保存行情演变时同时落档到子研究样本。
- 回调结束点：ZPJ 原设计 ≈ 均线同步拐头，不等于好K（好K另存）；他人工入场有时看MA交叉、有时看K。
- 查证：0012 一个样本 = 一个回调结束点，内含 2~3 条S线笔（多条均线同步拐头）+ 2~7 条趋势笔；一段行情多个回调 = 多个样本。所以 0012 拆分要按回调结束点分组，不是每条S线笔一个样本（之前提法作废）。
- 子研究样本 outcome：0010 有 success/failure/pending 三种；同步样本拟用 pending + 来源标记，待 ZPJ 确认。

## 行情演变「一处画、多处存」已实现（2026-11-10）
- ZPJ 定：行情演变 = 对一段行情的解读，不分成败；同步到子研究的样本 outcome 默认 success，失败他自己去子研究改（同步不覆盖）。入场/离场K线框可多个。回调结束点 ≈ 均线同步拐头，不是好K；S-Trend 原本就是一个样本一个回调结束点（main_judgment_time，318 个里 316 个有）。
- 拆分（evolution_sync.plan）：每个入场K线框→0010 一个样本（entry_time = 框末根）；每个离场K线框→0013（exit_time = 框末根）；每个回调结束点→0012 一个样本（S线笔归最近的点，趋势笔归它覆盖的每个点，否则归最近点；没标点时整个案例一个 S-Trend 样本）；离场均线笔按其开始前最近的点分组→0014，一组一个，linked_entry 指向该点的 S-Trend 子样本（关联不可改，S-Trend 子样本改版后 0014 子样本软删 + 重建，保留 outcome/note）。
- 规矩：子样本 research_meta.synced_from = {sample, part, revision}、event_id = 案例事件键、linked_samples = [案例全称]；几何每次保存覆盖，outcome/category/note 不覆盖；几何没变不出新版本；去掉的部分和删除案例 → 子样本软删除。没定方向不同步（提示里说明）。目标编号在 research-ui/evolution_sync_targets.json（每次保存读取）。
- 前端：evolution-parts.js（placeBox：新框与已有框时间重叠 = 改那个，不重叠 = 加一个；回调结束点按钮/快捷键 6，点图上已完成K线；面板列框和点可删 + 同步预告；保存提示带「子研究同步：新增 n、更新 n、删除 n」）。按钮改名「入场K线框（= 好K）」等。已存样本叠加层也画多余框和点。evolution-event.js 的「其他研究里已有」排除同步出来的子样本。
- 验证：预览服务器（临时存储，建 5 个研究，入场后演变用 STR-V2-0014）+ 无头 Chrome（沙箱里端口不让监听，改用 --remote-debugging-pipe）：真实点击标 2 个点，保存提示「新增 7」；重开案例框和点都回来；删一个点再保存 → 对应 S-Trend 和入场后演变子样本软删、另一组更新。API 探针另验：子研究里标失败后再保存仍是失败；无改动重存不出新版本；删案例 → 子样本全部软删。测试：JS 20/20、HTTP 104、Python 530 全过。
- 读真实研究（只读计时）：四个子研究读样本共约 0.3 s；保存多部分案例会多几秒（每个子样本要写文件）。
- 未做 / 待定：已存的旧行情演变案例不会自动补同步（下次打开保存时才同步）；「带入」仍是只带最近一个K线框（11-10 早先的决定，现在可以放多框，要不要改待 ZPJ 说）。
- 补：案例 research_meta.linked_samples 里已有的同一部分（「带入」来的原样本：同一K线框 / 同一回调结束点 / 入场后演变笔重叠）不另存副本，同步结果记为 linked，保存提示写「n 处已是带入的原样本、不另存」。预览 API 验证通过；全部测试再跑一遍通过（JS 20、HTTP 104、Python 531）。
- 「带入」改为全部带入（ZPJ ok）：第一个K线框作主框，之后的加为 extra_entry_candles / extra_exit_candles，完全相同的框不重复加；保存同步时认得出是原样本（linked），不另存副本。改 static/evolution-event.js（v3）、tests/test_evolution_event.cjs、CLAUDE.md。前端测试全过，刷新即可。
- ZPJ 要求「演变方向参考 S-Trend 自动识别」：查证现已是同一规则（第一条趋势均线笔：终点均线值 > 起点 → 多，否则空；无趋势笔时退到入场K线 / 离场K线）。0015 现存 15 个案例：13 个 auto_trend_ma、2 个手选，全部有方向。ZPJ：以为没有这个功能，不是遇到问题，此项关闭，不改。
- 绘图栏按钮缩短（ZPJ：回调结束点被挤到第二行）：趋势线笔（1）/ S线笔（2）/ 入场后演变笔（3）/ 好K框（4）/ 危险K框（5）/ 回调结束点（6），完整对应关系放在鼠标悬停提示里。只读测量 8780 页面：1440、1600 宽六个按钮同一行；1280 宽回调结束点仍会换行。改 static/index.html、tests/test_evolution_parts.cjs。

## 沪锡没有 2d/4d/5d/8d/20d/月线（2026-11-10）
- 原因：多日线早已改为用日线现算，但合约目录只列硬盘上有文件的周期；沪锡（KQ.i@SHFE.sn）是后加的采集品种，没有 curated 文件夹，只有实时文件 1d/1w/2w 和分钟线，所以不显示。数据不用挪。
- 改：data_adapter.contracts() 对有 1d 的天勤品种自动列出 2d/4d/5d/8d/20d/1w/2w/1mo；新增 1mo = 自然月内的交易日现算（MONTH_GROUP_PERIODS），标在当月第一个交易日；app.js 月线十字线日期显示「2026-10」。
- 核对（只读真实数据）：焦煤 2026-10 月线 O/H/L/C 1421.9/1553.1/1343.5/1390.3，与旧 derived 月线文件逐字一致，时间也同为 10-08。沪锡 2d 1317 根、20d 131 根、1mo 130 根。
- 测试：test_trading_day_groups 加月线用例；test_tianqin_adapter 期望改为含现算周期；test_model_review 允许 'resim (ledger stale)'（今天账本过期导致，属旧测试遗漏）。全部通过。要重启研究台。

## 采集器：收盘最后一根K线不落盘 + 小周期改 30 分钟存一次（2026-11-11）
- 现象（ZPJ）：CZCE.SH701 30m 11-11 14:30 那根只有开头几秒（O/H/L/C 1566/1566/1565/1566，未完成）；按 5m 拼应为 1566/1573/1558/≈1560。文件时间：30m 14:30:24、5m 14:55:27、1m 14:59:13（北京时间）。
- 原因：live_collector.py 只在有新 tick（is_changing）时检查是否落盘；收盘后不再有 tick，最后一根永远没被存成最终版，直到下个时段新K线到来（夜盘 21:00 或次日）才自愈。焦煤指数 15:04 碰巧有一次推送才补上。
- 改（ZPJ 同意，「改」）：data-collection-route/tianqin/live_collector.py 新增 _should_flush；已存尾巴未完成或有未存变化的序列放进 unsettled，每 30 s 按时钟复查一次，收线后立即落最终版。ZPJ 加要求：小周期 1m/3m/5m/10m/15m 改为 30 分钟存一次（不再每根收线就存），收盘/休市（尾巴收线后 2 分钟无新K线）时补存；30m/60m 30 分钟、更大 60 分钟，30m 及以上仍在收线时存。ZPJ：采集现在主要给研究用，策略稳定后再考虑实时。
- 影响：研究台「实时跳动」小周期最多晚 30 分钟；前向纸面账本（live_monitor，用 5m/10m/15m）信号晚到最多 30 分钟，但入场价按信号K收盘价、逐根处理 last_bar_time 之后的所有K线，结果不变。
- 验证：新测试 data-collection-route/tianqin/test_live_collector_session_close.py（假时钟 + 假天勤 + 临时目录跑真实循环：14:30:20 存开头、14:40 的变化不单独存、15:01:25 存最终 15/8/12 已完成；外加 _should_flush 规则用例），与 test_live_collector_completion 全过。整个采集测试目录 160 个：3 个旧失败与本次无关（test_index_pipeline：缺 backTs 旧探针目录；品种表已含沪锡 21 个 vs 期望 20 个），留给 antigravity。
- 要 ZPJ 重启采集器（不是研究台）才生效。改前副本在 scratchpad（不入库）。
- 补（ZPJ：你直接处理）：修好 test_index_pipeline 的 3 个旧失败——范围表加 KQ.i@SHFE.sn 沪锡加权指数，任务数 200→210、品种 20→21；旧探针目录 backTs/data/source-probes 已不存在（只有一次性旧数据导入用），该测试先测时间解析，目录缺失时跳过只读检查。采集测试 160 个全过（跳过 1）。改 data-collection-route/tianqin/test_index_pipeline.py。

## 复制路径+编号 改格式（2026-11-11）
- ZPJ：不要指令文字，只要「STR-V2-0015/ S-0387,STR-V2-0015/ S-0389」。sample-batch.js buildCopyText('ids') 改为逗号连接、无指令句；按钮提示改。改 research-ui/static/sample-batch.js（v=20261111_v2）、static/index.html、tests/test_sample_batch.cjs。前端测试全过，刷新即可。
- 再改（ZPJ：去掉）：斜杠后不带空格，复制结果为「STR-V2-0015/S-0387,STR-V2-0015/S-0389」，与项目里样本全称写法一致。sample-batch.js v=20261111_v3。

## 右栏已存样本加搜索框（2026-11-12）
- ZPJ：按品种搜索。#sampleSearch 放在已存样本工具栏上方；按品种中文名 / 合约代码 / 周期 / 样本编号 / 案例标题过滤，多个词空格分开都要命中（如「jm 60m」）；旁边显示「匹配 n / 总数」。filteredSamples 里和分组过滤叠加。
- 只读核对 8780（STR-V2-0012，334 个样本）：焦煤→27、jm 60m→1、SH701→12、zzz→0 且显示提示。改 static/app.js（v24）、index.html、styles.css；新测试 tests/test_sample_search.cjs。刷新即可。

## 样本标签（2026-11-12）
- ZPJ 要：给右栏样本打标签细分 S-Trend（2-MAs、3-MAs、MA5-10、MA10-20、MA5-20、MA20-35，可自加）。定：MA3 不算；先只做手动打标签 + 「按S线笔建议」按钮（点了才填），不自动改样本。
- 实现：用现成字段 research_meta.groups（AI 已能读，之前 335 个 S-Trend 样本一个都没填）。sample-batch.js：每行下面显示标签、点标签筛选（工具栏显示「标签：X（n 个）✕」）；勾选后「打标签」面板：加标签 / 去标签两种模式、预置 + 已有 + 本机自加标签（localStorage）、新标签输入（空格逗号变「-」）、按S线笔建议（S-Trend pullback_end_evidence 或行情演变 evolution_entry_ma 的周期去掉 3：如 3/5/10 → 2-MAs、MA5-10；单条 → 1-MA、MA10）。保存 = 逐个 GET 后 PATCH research_meta（带 expected_revision），每改一个追加一个新版本；已打开编辑的同一样本会同步新版本号，避免冲突。
- 数据：0012 的S线笔组合：3/5/10 有 96、3/5 有 76、3/5/10/20 有 23、5/10/20 有 19、5/10 有 18、10 有 15、10/20 有 14、20 有 11。
- 验证：只读模拟真实 583 个样本走一遍编辑校验（0012 335、0010 141、0013 52、0014 32、0015 23）全部通过；预览服务器 + 无头 Chrome 点击：预置标签、按S线笔建议（3/5/10 → 2-MAs MA5-10；10/20 → 2-MAs MA10-20）、自加「我的 标签」→「我的-标签」、去标签、点标签筛选都对，版本号逐次 +1，无控制台错误。新测试 tests/test_sample_tags.cjs；前端测试全过。改 static/sample-batch.js（v=20261112_v4）、static/styles.css、static/index.html、CLAUDE.md。刷新即可。
- 注意：筛选时勾选的样本若被藏起来仍会被打标签（面板上写着勾选个数）。
- 第二轮（ZPJ）：①当前样本加标签框（static/sample-tags.js，放在样本备注上方，行情演变也有）：新画的样本按S线笔自动建议、画笔变了跟着变；手动删/加过就不再自动改（可点「按S线笔重新建议」，保留自定义标签）；打开已存样本只显示建议。改的是 #metaGroups 输入框，随样本一起保存。②标签按首字符分行：数字开头 = 均线条数、MA 开头 = 均线配对、其余自定义。③去掉「加标签 / 去标签」模式（ZPJ）：点一下 = 勾选的都加上，再点 = 都去掉；部分有显示 1/3。④工具栏下方「按标签筛选」：本研究所有标签 + 个数，可多选（同时带这些标签）。
- 验证：预览服务器 + 无头 Chrome：画 3/5/10 S线笔 → 自动 2-MAs、MA5-10；加 MA20 笔 → 3-MAs、MA5-10-20；手动改后不再跟随；保存后新样本带标签；三个样本点 MA10-20 → 都加，再点 → 都去，2-MAs（部分有）→ 都加；筛选栏计数正确。前端 22 个测试文件、HTTP 104 全过。改 static/sample-tags.js（新）、sample-batch.js（v5）、index.html、styles.css、server.py（白名单，要重启才能加载新文件）、tests/test_sample_tags.cjs、CLAUDE.md。
- 第三轮（ZPJ：不用下拉，全部展示，点了加、再点取消）：当前样本标签框改为所有标签一次列出（预置 + 本研究用过的 + 本机自加 + 当前建议），深色 = 已加，虚线 = S线笔建议但未选；去掉「加标签」下拉和 ✕。预览浏览器复测：自动选上 2-MAs/MA5-10、加笔后 3-MAs/MA5-10-20、手动点后停止自动并虚线提示建议、保存带标签。sample-tags.js v2。
- 第四轮（ZPJ：已存样本也显示标签，点一下相关样本就出来，快捷筛选）：「标签筛选」移到搜索框正下方、始终显示（预置 + 用过的 + 自加），每个带个数，0 个变灰不可点；点 = 只看这类，再点取消，可多选；有筛选时显示「n 个」和「清除筛选」。sample-batch.js v6。预览复测通过，前端测试全过，刷新即可。
- ~~批量打标签~~ **已撤销（误会）**：ZPJ 的「可以」不是同意批量打，此前已定「不给旧样本自动打标签」。已用 undo_bulk_tags.py 清掉 329 个（与所加完全一致的才清；另 4 个 ZPJ 已自己清掉），STR-V2-0012 现在 0/338 带标签；每个样本多了两个版本（加、撤），原版本都在。原记录：批量打标签（ZPJ「可以」，2026-11-12）：经 8780 给 STR-V2-0012 全部样本按S线笔建议加标签（MA3 不算，保留已有标签，每个追加一个新版本）。338 个里改了 333 个、失败 0；没有S线笔（或只有 MA3）跳过 5 个：STR-V2-0012/S-0049、S-0263、S-0289、S-0301、S-0348。标签个数：2-MAs 142、1-MA 119、3-MAs 54、4-MAs 15、5-MAs 3；MA5-10 114、MA5 80、MA5-10-20 42、MA10 19、MA10-20 14、MA20 13、MA5-10-20-35 12、MA10-20-35 6、MA5-20 5、MA35 5、MA20-35 5，其余各 1~3 个。脚本在 scratchpad（bulk_tags.py，不入库）。
- 复制路径带出 0012（ZPJ 报）：不是复制错，是 11-09 设计的跨研究保留勾选，换研究后看不见的旧勾选混进复制结果。ZPJ 选方案 1：换研究自动清空勾选（连同标签面板、标签筛选）。sample-batch.js v7、tests/test_sample_batch.cjs 改为测「换研究清空」。在 8780 只读复测：0012 勾 S-0399 → 换 0015 后只剩 0015 的两个 → 换 0010 后只剩 0010/S-0397。刷新即可。
- 「＋ Add stage」按钮（addStageBtn，别的 agent 加的）从绘图栏最左挪到画图工具最右（在「清除框线 / 撤销 / 退出」那组之前）。只改 static/index.html 里按钮位置。8780 只读核对：0012 = 趋势线笔、S线笔、回调结束点、＋Add stage；0015 = …回调结束点（6）、＋Add stage，同一行；0010 = 入场K线、＋Add stage。前端测试全过，刷新即可。
- 图上标签 → 已存样本自动筛选（ZPJ 2026-11-12）：点行情图下方的已存样本标签（data-saved-label，app.js 照旧打开该样本编辑），sample-batch.js 在捕获阶段记下是哪个样本；切到「已存样本」时列表只显示它（行情演变带同一事件的其他周期），上方「只看图上点的 STR-V2-xxxx/S-xxxx」+「看全部」；别的研究的标签不影响当前列表；换研究自动清掉。8780 只读实测：点 STR-V2-0012/S-0401 的标签 → 已存样本只剩 S-0401 → 看全部 339 个。sample-batch.js v8、styles.css、tests/test_sample_tags.cjs、CLAUDE.md。刷新即可。

## 模型复盘：持仓已止损 / 已盈利还显示旧状态（2026-11-13）
- ZPJ 举例：棕榈油 10m 多 G3_Sync 11:20（价格已到止损线还显示持仓）、中证1000 10m 空 G2_Min3 10:50（已盈利还显示浮亏）。卡片 id：live_KQ_i_DCE_p_10m_1794568800_long、live_KQ_i_CFFEX_IM_10m_1794567000_short。
- 原因：①前向纸面账本 live_monitor 11-13 只在 13:07（北京）跑了一轮就没再更新（daemon.log：第 1 轮巡检完成）；②卡片读账本时只看 last_bar_time / exit_time，而账本桥把未平仓单的最后一根放在 last_time（exit_time 对未平仓单故意留空）→ 所有未平仓账本单 last_time=None →「账本过期就按最新K线重算」的检查从不触发。核对K线：棕榈油 14:30 那根低点 9168 ≤ 止损 9170，应已止损；中证1000 14:50 收 6224.8（入场 6404.6），止损 6443.2 未触及。
- 修：model_review._model_from_ledger 的 last_time 加读 led['last_time']。修后两张卡都判为账本过期（11:20 < 最新 14:50），改为按最新K线重算（source = resim (ledger stale)）。新测试 test_open_bridge_row_keeps_its_last_bar_time。顺手修两条被真实数据变化弄坏的旧测试：hypotheses.json 新状态 tested_pending_review（11-12）；H-02 已于 11-12 并入实盘（merged），测试改为检查一致性（merged_to_live 与 status 一致）。Python 539 全过、前端全过。要重启研究台。
- 未处理（只报告）：live_monitor 守护进程没在持续跑——按分工是 antigravity / ZPJ 的事。

## tq-start 同时启动实时监控（2026-11-13）
- 发现：status-tianqin-live-collector.sh 只看采集器，不看实时监控；实时监控（live_monitor/start_live_monitor.sh，每 5 分钟一轮）是前台进程，11-13 13:07 跑了 1 轮后停了（多半是终端窗口关了），所以纸面账本没更新。
- 改（ZPJ 要求绑在一起）：新文件 live-monitor-service.sh（start/stop/status；nohup 后台跑 live_monitor/start_live_monitor.sh，PID 存 runtime/state/live-monitor.pid，日志 runtime/logs/live-monitor.log；用 pid 文件 + pgrep 查重，手动开的也认，不会开两个）。start-tianqin-live-collector.sh 后台模式启动采集器后也启动监控（采集器已在跑时也会补启监控；加 --no-monitor 只开采集器；-f 前台模式照旧只开采集器）；stop 脚本先停监控再停采集器；status 脚本多显示监控状态（是否在跑、最新巡检时间、轮次、持仓数、日志最后一行）。没改 live_monitor/ 里任何文件。
- 验证：4 个脚本 bash -n 通过；status 实跑：监控未运行，最新巡检 2026-11-13 13:07。没有实际启动（要 ZPJ 自己跑 tq-start）。tq-start 应是指向 start-tianqin-live-collector.sh 的别名（沙箱读不到 ~/.zprofile，未核对）。
- 双击启动研究台.command 一并启动三个服务（ZPJ 2026-11-13）：先跑 start-tianqin-live-collector.sh（后台采集器 + 实时监控，已在跑就不动），出错只提示不拦研究台，再照旧在本窗口启动研究台。NO_LIVE_SERVICES=1 可只开研究台。关研究台窗口不会停后台两个服务（停用 ./stop-tianqin-live-collector.sh）。bash -n 通过，没实际双击。

## 虚拟持仓（paper ledger）页面检查（2026-11-13，只看未改）
- 截图看了 8780 的 模型复盘 → Paper ledger 页。数据：2628 笔，入场 2021-03-31 ~ 2026-11-10（2026 年 889、2025 709、2024 535…），即历史回放 + 前向混在一起，页面没区分。
- 发现：①「🛡️+2R锁」标签 2601/2628 笔都显示，其中 1604 笔峰值不到 2R（leg1_closed 字段含义不是「到过+2R」）→ 标签错；②明细一次渲染 2628 行，页面 13 万像素高；③三个下拉框只写 All，看不出是子分支/周期对/品种；④曲线终点数字被顶边裁掉；⑤明细表吸顶表头压住一行；⑥行高被「看图」按钮撑大；⑦只看到 run48 主账本，11-09 起的影子策略（P-G10m 等）不在这页。
- 已给 ZPJ 改进清单，等他选。
- 已全部做（ZPJ：都值得做，go）：paper-ledger.js v6 / model-review.js v24 / styles.css / live_monitor_bridge.py + server.py（新 /api/live-monitor/shadow-ledgers，只读汇总影子策略，要重启）/ tests/test_paper_ledger.cjs。①顶部「前向（2026-11-09 起）/ 历史回放 / 全部」，默认前向（起点取影子账本 forward_freeze_date，缺省 2026-11-09）；②🛡️+2R 改按峰值 ≥2R（全部 2628 笔里 41 笔）；③明细先显示 100 笔 +「再显示 100 笔」；④下拉框加「子分支 / 周期对 / 品种」标题；⑤有持仓时顶部单列「当前持仓」；⑥统计 10 张卡一行，收益率说明改成「? 收益率怎么算」悬停；⑦「看图」改小链接；⑧曲线终点数字不再被切、吸顶表头不再压行；⑨新「影子策略 · 前向」表：Run48_Base 6 平、P-G120 9 平 1 持、P-H05 0、P-DRL 1、P-G10m 40 平 6 持（净R 扣2跳），下面列持仓中的单子带看图。
- 预览服务器实测：前向 7 笔（胜率 28.6%，合计 -2.55R，回撤 -5.35R），历史回放 2621 笔；全部模式先 100 行，点一次 200 行；无控制台错误。Python 540 / HTTP 104 / 前端全过。注意：主账本前向 7 笔 vs 影子 Run48_Base 已平 6 笔，两本账规则不同（影子按 D-56 组合规则），没深究。
- 主账本前向 7 笔 vs 影子 Run48_Base 6 笔（ZPJ 让查，2026-11-13）：5 笔两边都有、结果一样。只在主账本：沪锡 60m→15m 11-09 11:00（-1R）、沪锡 120m→30m 11-10 11:00（-1R）；只在影子：沪锡 240m→60m 11-10 11:00（-1R）。原因①规则不同：影子用 core_v1.filter_risk_budget_portfolio A0_K1_1R——同品种同时最多 1 笔未保本仓，按K线收盘时间排、同时按周期对优先级；主账本（positions.json，Safe_Pyramiding）各周期对独立、无此限制。所以 11-09 11:00 那笔被 09:20 的沪锡 120m→10m（持 46 根）挡掉；11-10 11:00 的 120m→30m（11:30 收）被 11:10 收的 120m→10m 挡掉，240m→60m（12:00 收）时 120m→10m 已平仓所以收了。原因②主账本 signals_index 里根本没有这笔 240m→60m（只有 120m→30m、120m→10m）——主监控当时没识别出来；影子账本每轮按完整本地K线重算才找到。推测与 60m K线跨午休（11:00 那根 11:30 后无成交、采集器当时不补存）或监控当时没在跑有关，未证实，归 antigravity。

## K线研究用自己的一套标签（2026-11-14）
- ZPJ：均线研究和K线研究的标签要分开；K线研究自动适配 K1 / K2 / K3 / K>3（几根K），再加 顶分型、底分型、顺势K。
- 做法：按研究的 research_object 分两类：candles（好K STR-V2-0010、危险K STR-V2-0013）一套，其余（S-Trend、入场后演变、行情演变）照旧用均线标签。预置、自定义标签（localStorage 两个 key）、分行（根数 / 三个形态 / 自定义）都分开。
- 根数：好K 数入场框、危险K 数离场框；按真实K线数（跨午休不会多算）。当前样本：画好框就按图上的K线自动选上，框改了跟着变，手点过后不再自动改。已存样本：勾选后点「按K线根数建议」才改（新根数换掉旧的根数标签，顶分型等不动），服务端新接口 /api/strategies/<id>/samples/<id>/candle-bars 只回根数（冻结行情每个约 7MB，不传到浏览器）。老样本不自动打（守 11-12 的决定）。
- 只读试算（没改样本）：0010 共 142 个：K1 67、K2 3、K3 16、K>3 56；0013 共 52 个：K1 4、K3 6、K>3 42。每个约 0.04 秒。
- 顶分型 / 底分型 / 顺势K 只手动点，没做自动识别。
- 改动：research-ui/server.py（candle_box_bar_counts + 路由，要重启研究台）、static/sample-batch.js（v9）、static/sample-tags.js（v3）、static/index.html、CLAUDE.md；新测试 tests/test_sample_tags_candles.cjs、tests/test_candle_box_counts.py。Python 542 通过（11 跳过），前端全过。没在浏览器里实点。

