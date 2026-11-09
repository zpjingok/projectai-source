# 2026-11-07 — Live signal review (实时信号复盘) + workbench UI: discussion only

Status: **discussion, nothing built.** ZPJ said "进讨论，不施工". No code changed.

## What ZPJ raised
1. The live review panel is too dense and messy; long and short are mixed together.
2. Do "存入样本库 (STR-V2-0012)" and "保存当前标注 (S)" duplicate each other?
3. "虚拟持仓" (paper positions) is good: you can see opens, closes and the return of each trade.
4. V2 dual engine (V2 双引擎) is abandoned and can be removed.
5. Should this be merged into the Model Review mockup (`e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/`)?
6. Any other UI or feature improvements across the workbench?

## Facts measured (live_monitor/state, read 2026-11-07)
- `signals_index.json`: **208 signals**, 2026-09-08 21:30 → 2026-11-06 22:45.
  - All 208 are `fractal_penetration` + `tier1_action`. So the filters 全部 / 跨周期穿透 / Tier 1 all show the same 208, and Tier 2 = 0. **The filters don't separate anything.**
  - Direction: short 158, long 50.
  - TF: 10m 92, 15m 47, 30m 39, 5m 30. Pairs: 60→10 50, 60→15 47, 120→10 42, 120→30 39, 30→5 30.
  - 28 groups where the same symbol + bar + direction fired from more than one pair (up to 4 cards for one event).
  - No symbol-day had both a long and a short.
  - reviewed = 0, saved_sample_id = 0 (in the current index).
  - The signals start 2026-09-08, so part of this ledger is a local replay, not truly live.
- `positions.json`: 4 open, **204 closed**.
  - 62 winners (30.4%), mean +0.136% per trade (in-sample paper ledger, raw, zero cost).
  - Exits: sl_normal 128, mfe_decel_exit 40, trailing_profit_stop 17, sl_gap 14, time 3, sl_intrabar_retrace 2.
  - Long 49 / short 155.
- The V1 monitor runs `e08_backtest/runs/2026-11-06_43_横盘过滤与MFE离场解剖_antigravity` (config `strategy_engine.run = "43"`: S4B_pure_sync + F2_anti_chop + X1_mfe_decel + Safe_Pyramiding, hold max 48).
  - Note: the number 43 is used by two folders (that antigravity run and Claude's mockup).
- STR-V2-0012 already holds **17 sample files built on `live_snapshot` datasets** (16 outcome=success, 1 failure), mixed in with ZPJ's hand-drawn samples.
- **0** samples anywhere in `strategy-research-v2/` use `live_snapshot_v2` datasets, so removing V2 breaks no saved sample.

## Answer to Q2: the two save buttons (code read)
They are mostly the same action with three differences:

| | 💾 存入样本库 (banner) | 保存当前标注 (S) (right pane) |
|---|---|---|
| Target strategy | forced to `config.target_strategy_id_for_review` (0012); falls back to any entry-MA strategy | whatever strategy is selected; loading a live signal auto-switches to 0012, so it's usually the same |
| Marks the signal reviewed + writes `saved_sample_id` back | **yes** | **no** (the signal stays "待复盘" forever) |
| Default outcome | `success` if missing (`live_monitor_bridge.py` save_reviewed_sample) | the form value, which the V1 loader sets to `success` |

- Code: `live-monitor.js` saveReviewedSample → `/api/live-monitor/signals/<id>/save-reviewed-sample` → `live_monitor_bridge.save_reviewed_sample`. S → `app.js saveSample` → the normal sample route; the `live_snapshot:` dataset is resolved by `resolve_live_snapshot_dataset`.
- Conclusion: it's a real duplication **and** a trap. Saving with S never links back to the signal.

## Claude's proposal (pending ZPJ decision)
**Main recommendation: merge.** Live signal review becomes one source inside the Model Review page (run 43 mockup design). Both do the same job: the machine proposes an entry → ZPJ judges it → samples get filed → the strategy evolves. The mockup already has what live review lacks:
- a macro + micro dual chart;
- the future hidden until judged;
- Q Good / W Bad / E So-so;
- reveal of the model trade with R;
- the workbench pens;
- explicit per-target filing (0012/0010 entry, 0014 evolution, 0013 exit K), nothing ticked by default, tagged `source: model_review`.

Model Review page, proposed layout:
- Source switch: **实时信号 (live ledger)** | 历史候选 (scan). Later: 样本批次.
- Queue = one line per **event** (dedupe symbol + bar + direction across pairs and list the pairs inside). Columns: time, symbol, pair, direction, status, result R.
- **Long and short separated:** a direction toggle 多 / 空 / 全部, or two lanes. Default view = un-judged + last 3 trading days.
- Real filters only: direction, symbol, pair, status (未判 / 已判 / 已入库), result (盈 / 亏 / 持仓中). Drop the Tier1 / Tier2 / 跨周期 / V2-engine chips.
- Keyboard: J/K next/previous, Q/W/E judge, S file. Judging replaces "仅标已读".
- **One save path:** S = file-selected, which always links the sample back to the signal. Remove the second button.
- Outcome must not default to `success` for machine-proposed entries; it comes from ZPJ's Q/W/E judgement.
- 虚拟持仓 tab kept, plus a stats strip: count, win%, average R, split by direction / pair / symbol / TF, and an equity curve in R. Clicking a row opens the chart with entry, stop and exit drawn.
- The top badge counts only un-judged recent signals (today the red 208 is noise).

**Caveat: primary-source mixing.** Samples that start as machine drafts, if saved into 0012 unchanged, feed the model's own output back in as "ZPJ positives". Tag them `source: live_monitor` / `model_review` so stats can include or exclude them. The existing ones are resolved: deleted, see below.

**V2 removal scope (when ZPJ says go):**
- `live-monitor.js`: backend switch, port 8781 fetch, engine filters, diagnostics `<details>`, updateSavedV2Sample, saveCurrentV2.
- `app.js`: the `live_snapshot_v2:` branches (about 5 places).
- `live_monitor_v2/`: archive to `handoff/archive/`, don't delete.
- Root CLAUDE.md line "Shared code at e08_backtest/*.py is read-only (live_monitor_v2 imports it)": may relax; needs ZPJ's ok. Also check whether `e08_backtest/dual_engine.py` / `scorer_v5.py` are V2-only (they import `aesthetic/`).

**Whole-workbench ideas (not checked click-by-click):**
1. The top bar has about 10 flat items. Group them into modes 标注 | 匹配复核 | 模型复盘, and put 合约目录 / 打开本地策略文件夹 / 收起右栏 in a "更多" menu.
2. 每日审美复核 → replaced by Model Review (already planned in the mockup). Keep the ~2000 labels read-only and the `/api/aesthetic` routes.
3. The right pane has many tool sections, including legacy ones (旧版总体范围, 旧综合区, 研究归类与过程标注, 预警笔). Show only the tools for the current strategy purpose, and fold the legacy ones behind one "旧格式" toggle, or retire them if no sample uses them. Needs a usage count first; the page text dump includes hidden sections, so this is not verified yet.
4. The right-pane default 后续走势 = 成功 is fine for hand-drawn positives but wrong for machine proposals (see above).

## Decisions locked + done (2026-11-07)
- **`live_monitor_v2/` deleted outright, no archive (ZPJ).** It was 2.5 GB. Nothing was listening on port 8781 at the time. ✅ Done.
- **V2 mentions removed from 3 files.** ✅ Done.
  - `live_monitor/live_monitorstart_live_monitor.sh.md`: the V2 start commands are replaced with `./live_monitor/start_live_monitor.sh` (`--once` for a single scan).
  - `e08_backtest/README.md` and root `CLAUDE.md`: **the e08 read-only rule is KEPT, with the reason changed.** Claude had first said the rule would drop, but then found the V1 live monitor runs `runs/2026-11-06_43_横盘过滤与MFE离场解剖_antigravity/run.py`, which does `from engine import prepare_series`, and older runs import `engine.py` too. So editing `e08_backtest/engine.py` in place would still change the live monitor. ZPJ can still ask to drop the rule.
- **Frontend V2 code (`live-monitor.js`, `app.js` `live_snapshot_v2:` branches) left alone for now.** It comes out together with the save-button fix.
- **The 16 active live-snapshot samples in STR-V2-0012 are deleted** through the workbench API (`DELETE /api/strategies/STR-V2-0012/samples/<id>`, soft delete with a revision, the normal workbench path). ✅ Done.
  - IDs: S-0217–0224, S-0226, S-0227, S-0229–0231, S-0292, S-0293, S-0298. S-0225 had already been deleted earlier.
  - 0012: **302 → 286 active**, 0 live-snapshot samples left.
- **Top bar: no "更多" menu (ZPJ).** 合约目录 / 打开文件夹 / 收起右栏 stay directly visible, because one extra click every time is worse.
  - ~~Proposal: put them in a 更多 menu~~ — **abandoned.**
  - Still open: grouping by mode (标注 | 匹配复核 | 模型复盘) without hiding anything.
- ZPJ: "不用考虑 git 的问题". Git recoverability is not a factor (saved to memory `zpj-does-git`).

## Right-pane tool audit (active samples, read 2026-11-07, after the deletion above)
467 active samples: 0010 = 117, 0012 = 286, 0013 = 40, 0014 = 21, 0015 = 3.

**Tools actually used:**

| Strategy | Used | Count |
|---|---|---|
| 0010 K-好K | 入场K线 box (`entry_candles`) | 117/117 |
| 0012 S-Trend | 趋势线笔 `trend_context` 1059 segs; S 线笔 `pullback_end_evidence` 739 segs; 回调结束点 `main_judgment_time` | 286/286 have segs; 284/286 have a judgment point |
| 0013 危险K | 离场K线 box (`exit_candles`) | 40/40 |
| 0014 均线离场 | 入场后演变笔 `post_entry_evolution` 63 segs; 入场背景笔 `entry_background` 43 segs; 演变状态 (adverse 20, healthy 1); 持仓判断点 `exit_review.judgment_time` | 21/21; judgment point 16/21 |
| 0015 NiceTrend | evolution pens `evolution_trend_ma` 19 + `evolution_entry_ma` 11; title; 1 exit_candles | 3/3 |

**Used by 0 active samples anywhere** (candidates to fold away or retire):
- 背景框 (context), 入场均线框, 离场均线框, 开仓止损线 / 止损线吸附, 补充入场点 + 自动止损参考, 旧综合区.
- 0014 extras: 持仓意图 继续拿 / 减仓 / 离场 / 不确定 (5–8), 预警笔, 触发笔 (3), S 锚点 (4), 关联事件, 判断备注.
- 0015 legacy: 旧版总体范围与阶段, 阶段框, 阶段关联, 整段行情讲解.
- 研究归类与过程标注 (研究族 / 组别 / 主要 MA / 过程阶段 / 观察时点 / 确认时点).
- Box notes (入场框-均线备注 etc.). The sample note is used 1 time total (0012).
- `category` is always `pending` (never set). `outcome` = success for almost every entry sample (0010 116/117, 0012 283/286, 0013 40/40); 0014 is all pending.

**What this means:** each strategy really uses 1–3 tools. Proposed rule, not built: the right pane shows only that strategy's used tools by default, and everything else goes behind one "其他工具（未使用）" fold, or is retired.
- Caveat: "0 samples" ≠ "never wanted". Some are new (0014's 持仓意图 / S 锚点 were added recently). ZPJ decides which to retire and which to keep folded.

## Correction (later the same day): the right pane is already filtered per strategy
The "too many tools" point above came from a page-text dump that includes hidden sections. `app.js renderQuickDrawingTools` already hides tools by purpose/object:
- **0010 shows only 入场K线** (screenshot confirmed). **0013 shows only 离场K线.**
- **0012 shows** 趋势线笔 / S 线笔 / 回调结束点. 入场判断点 / 止损线 / 补充入场点 are retired for entry-MA (`entryMaToolRetired`). **Exception:** they come back when a live signal is loaded (`state.activeLiveSignal`).
- 研究归类与过程标注 (`processStageTools`) is always hidden.

**Visible but used by 0 samples (the real list):**
- **0014 均线离场:**
  - 关注均线笔 (1). 0014 segs are only post_entry_evolution 63 + entry_background 43.
  - 预警笔, 触发笔 (3), S 锚点 (4), 持仓意图 继续拿 / 减仓 / 离场 / 不确定 (5–8), 关联事件, 判断备注.
  - Probably also 离场均线框 (inferred from code, not confirmed on screen).
- **0015 NiceTrend:** 旧版总体范围与阶段 (画总体范围 / 阶段框 / 阶段关联 / 整段行情讲解).
- **Live-signal mode on 0012:** 入场判断点 / 止损线 / 补充入场点 + 自动止损参考.

## ZPJ 2026-11-07 (later): merge yes, but don't build yet
- Live signal review **will merge** into Model Review. **Not building yet.** First review the mockup's features/UI for changes.
- The build-slice order (V2 cleanup / save fix / dedupe / stats) is **parked**. It gets done together with the merge.

## Mockup review (run 43 `model_review_mockup`), Claude's proposed changes
Read `template.html` in full. Couldn't screenshot (the sandbox blocks headless Chrome), so this is from code.

**Must-fix before building (conflicts / consistency):**
1. **Key conflict.** The workbench uses W = 多 / E = 空 (`handleDirectionShortcut`). The mockup uses W = Bad / E = So-so. The workbench 0014 keys (1 关注均线笔, 2 持仓判断点, 3 触发笔, 4 S 锚点, 5–8 intent) also differ from the mockup's 4 = evolution pen / 5 = exit K. Needs one keymap. ZPJ decides.
2. **Trade result source.** The mockup re-implements **run 42** exits in JS. The live ledger runs **run 43 antigravity** (X1_mfe_decel + Safe_Pyramiding). On the merged page, R must come from the same Python engine/ledger that produced the signal, or the card and the 虚拟持仓 numbers disagree.
3. **Filing to 0010 needs an 入场K线框** (all 117 samples are `entry_candles` boxes). The mockup has no K-box pen. Add one or drop the 0010 target.
4. **Filing to 0014 needs** 演变状态 (adverse 20 / healthy 1), 入场背景笔 (43 segs in use) and 持仓判断点 (16/21). The mockup only has the evolution pen.
5. **0013 exit K is a bar range** (start/end) in all 40 samples. The mockup picks a single bar; allow dragging over several bars like the workbench.
6. **Chart engine.** The mockup draws SVG with MA 3–168. The workbench uses its own chart + pen code and now shows MA300/600. Reuse the workbench chart + pens so samples come out in the identical format (server `enrich_ma_segments`).

**Needed for the live merge:**
7. Source switch: 实时信号 | 历史候选 | 样本批次. The "review pack" select = model version, with a separate ledger per version so stats don't mix.
8. Queue:
   - One line per event (dedupe symbol + bar + direction; the pairs are listed inside).
   - 多 / 空 split; filters: symbol / pair / status; newest first, grouped by date.
   - **No result or R in the queue before judging** (it would spoil blind review). The result filter is only for judged cards.
9. Open (unclosed) positions: judge the entry now; the result shows as "待揭晓" and the card comes back when closed.
10. 虚拟持仓 tab with a stats strip (count / win% / average R by direction, pair, symbol, TF, plus an R equity curve). A row click opens the card.
11. New signals every 5 min: the badge and queue update without disturbing an in-progress drawing (the old live-monitor epoch/stamp guards).
12. One event, several pairs → a macro TF switch (60m / 120m) on the card.

**Improvements:**
13. **Strips = the real model's gate values at the trigger** (pace / dip / delta / sync, F2 anti-chop, macro filter; pass or fail per layer) instead of demo features. A Bad card then shows which layer let it in, which feeds the ablation / strategy evolution directly. Map the reason chips to those layers.
14. Reasons for Good too. Custom reason chips that persist.
15. After reveal, exit K (pen 5) also computes **your exit R vs the model exit R** (exit is ZPJ's weakest area).
16. The right column is too long: pin Q/W/E at the top, make filing sticky at the bottom, fold the key list into a "?" and the trigger-readings table.
17. Drag to pan left for more context (the wheel only changes the bar count from the right edge).
18. A hover crosshair synced across macro and micro (time-linked).
19. Page language: the workbench is Chinese. Chinese main for the real page? (The mockup is bilingual per the demo rule.)
20. Bad-with-no-better-entry negatives: decide where they're stored so backtests can use them as lookalike-false.

## 2026-11-08 — ZPJ answers + mockup v4 built (same folder)
**ZPJ decisions:**
- Mockup items 2–18 and 20: OK. Language: **bilingual**. **Pens on both charts.**
- Item 1 (keys): **decide after the features are settled.** ZPJ wants Model Review consistent with the outer workbench, or the outer functions moved into this page, so a change in one place carries over → the build should reuse the workbench chart / pen code.
- Item 2 (R source): Claude decides → **the live ledger's numbers; re-marked entries via run 43 `simulate_single_exit_trajectory`.**
- Item 3: add the 入场K线框 pen to the mockup. Item 5: the exit K box takes a bar range, like 0013.
- Item 4 (0014): Claude decides.
  - Required: evolution pens + 演变状态 (良性 / 劣性 / 暂不确定).
  - 入场背景 optional, via a checkbox that carries the model highlights. The model highlights ≠ ZPJ's 入场背景笔: they're machine marks written by `run_strategy_adapter.py` (MA3/5 pullback_end_evidence, MA20/35/60 trend_context).
  - 持仓判断点 not asked (optional in 0014).
- Item 12 (single-TF trigger): Claude designed it. The top chart = a **reference macro** (×4–6), with a "仅参考，非触发条件" badge, TF chips and collapse.
- Mockup stays in `e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/` (no new folder).

**Built (v4)** — `model_review_mockup.html` (4.5 MB), `make_mockup.py`, `template.html`, `README.md`. Full feature list in that README.
- Live = 48 events (last 3 days, deduped), History = 8 raw run 43 signals, Batches = 3 of ZPJ's 0012 samples (single TF).
- **Checks:** 44/44 closed live trades = run 43 re-simulation (≤ 0.02R), 4 open. 48/48 live + 8/8 history trigger bars pass all 9 gate rows. So the gate strips reproduce the engine.
- Paper ledger tab numbers (as-is, in-sample paper):
  - 208 trades: 4 open, 204 closed. Win 30.4%, avg +0.17R, sum +35.00R.
  - Short 155: 35% win, +0.43R avg. Long 49: 16% win, −0.65R avg.
  - Exits: stop hit 128 (−1.00R each); MFE stall exit 40 (100% win, +3.83R avg); trailing 17; gap stop 14 (−1.35R avg).
- Batch example: ZPJ's sample S-0270 (SHFE.ni 15m) fails 5 of 9 run 43 layers against 60m (order, anti-chop, zone, sweet spot, converged). It's a diagnostic of how far the engine is from that hand sample, not a verdict.
- The engine is loaded read-only via `live_monitor/run_strategy_adapter.py`; nothing in `e08_backtest/*.py` or the antigravity folder changed.
- Walkthrough states: add `#judged`, `#ledger` or `#batch` to the URL.

## 2026-11-08 — Keymap design (discussion, not built)
**ZPJ answers to keymap v1:**
- **No direction keys at all.** Long/short is decided automatically. W/E for 多/空 goes away, which frees W/E.
- **Esc: keep the current function** ("这个功能保留"). Claude's reading: Esc exits the pen; with no pen active it clears the draft (today's behavior). Pending ZPJ confirming that reading.
- The daily aesthetic review is probably unused from now on; effort moves to reviewing monitor signals. Its keys don't constrain anything.
- ZPJ suggested modifier + digit (Control / Option) to separate pen groups. → keymap v2 below.

**Keymap v1 (abandoned):** global pens 1–8 in one row, judging by Z/X/C, W/E kept for direction. ~~Replaced by v2.~~

**Keymap v2 (Claude proposal, pending ZPJ):**
- **Plain digits = before-entry pens:** 1 趋势线笔 · 2 S 线笔 · 3 回调结束点 · 4 入场K线框.
- **⇧ + digit = after-entry pens:** ⇧1 入场后演变笔 · ⇧2 入场背景笔 · ⇧3 持仓判断点 · ⇧4 离场K线框.
  - Same digit = the paired idea: 4 入场K ↔ ⇧4 离场K.
  - 0014's digits stay the same as today (1 / 2 / 3), just with ⇧.
- **Why ⇧, not ⌥ or ⌃:**
  - ⌥1–4 is already "switch top strategy" in the workbench (`handleTopStrategyShortcut` accepts ⌘ or ⌥ + Digit1–4).
  - ⌃ + digit / ⌃ + arrow are macOS desktop (Mission Control) switches, and ⌃-click = right-click.
  - ⇧ is one left-hand pinky press. Read it by physical key (`e.code`), because ⇧1 types "!".
- **Changes to the workbench:**
  - 0012 unchanged.
  - 0010: 1 → 4. 0013: 1 → ⇧4.
  - Alias: on a strategy with exactly one tool, plain 1 still works.
  - 0014: 1 / 2 / 3 → ⇧1 / ⇧2 / ⇧3. Option: on an exit-only strategy page, plain digits also work.
  - 0015: 1 / 2 = 1 / 2, 4 = 4, 5 → ⇧4. Its 3 离场均线笔 (0 uses) → retire or ⇧5.
  - 0014's legacy keys (关注均线笔, 触发笔, S 锚点, 持仓意图 5–8; 0 uses) → retire, or intents on ⇧5–⇧8.
- **Judging:** Q 好 / W 差 / E 一般 again (ZPJ's own v3 choice; no longer clashes now that W/E direction is gone).
- **Others:**
  - R = re-mark entry; S = save / file selected; ⌘Z = undo.
  - Esc = exit pen; with no pen active, clear this card's marks (kept like the workbench).
  - Tab = show / hide overlays (saved marks / model highlights).
  - Space = next unjudged; ← → = previous / next; T = switch macro TF, ⇧T = collapse it; ? = key help.
  - ⌘1–4 / ⌥1–4 = switch strategy (workbench, unchanged).
- Caveat: with a Chinese IME active, letter keys get swallowed. Digits, ⇧ + digit, Space, Esc, arrows and ⌘Z are unaffected. Proposal: show a hint "请切换到英文输入" when that happens.

## 2026-11-08 (later) — keymap v3 (discussion, not built)
**ZPJ:**
- **Don't change the workbench's keys at all** (hard-won habits). The functions behind them are the same; where some keys differ, leave them.
  - → keymap v2's "workbench changes" list is **abandoned**.
- **Esc = keep exactly what the workbench does today.** Checked in code (`handleEscapeShortcut` → `clearCurrentDraft`): one Esc **clears the whole current draft and exits the tool**; it can't be undone (the undo stack is cleared).
  - Exiting a pen without clearing = press the same pen key again (the keys toggle), or the 退出当前工具 button.
  - (Claude's earlier reading "exit the pen first, clear only when no pen is on" was wrong.)
- **趋势线笔 and 入场背景笔 are the same thing.**
  - Data agrees: both are pre-entry MA background. 0012 `trend_context` mostly MA35/60/50/20/120; 0014 `entry_background` (15 samples) mostly MA20/10/35, i.e. somewhat faster MAs, same idea.
  - → In Model Review: **one pen (趋势线笔)**. When filing to 0014, the trend pens go in as `entry_background` automatically (a checkbox, default on), and the model highlights are an optional add.
  - The workbench's own 0014 page keeps its 入场背景笔 (keys unchanged).

**Keymap v3 = Model Review only (the workbench stays as is). Claude proposal:**
- **Pens, one plain row (no modifier needed, since the merge leaves 6 pens):**
  - 1 趋势线笔 · 2 S 线笔 · 3 回调结束点 (same as 0012)
  - 4 入场K线框 · 5 离场K线框 (same as 0015's 4 / 5)
  - 6 入场后演变笔 · optional 7 持仓判断点
- Press the same digit again = exit that pen (like the workbench).
- Alternative B: the ⇧ group (⇧1 演变笔, ⇧4 离场K线框) — kept only as a fallback.
- **Other keys:**
  - Q / W / E judge; R re-mark entry; S save / file.
  - ⌘Z undo; Esc = clear this card's marks + exit the pen (workbench behavior); the Q/W/E label stays.
  - Tab overlays; Space next unjudged; ← → previous / next; T / ⇧T macro TF switch / collapse; ? help.
  - No direction keys.
- **Known differences from the workbench (accepted):**
  - 0010 / 0013 open their single box tool with 1; here it's 4 / 5.
  - 0014 opens 演变笔 with 1 and 持仓判断点 with 3; here it's 6 / 7.
  - W / E = 多 / 空 in the workbench; here W / E judge.

**ZPJ locked keymap v3 (2026-11-08):**
1. **Pens 1–6 in one plain row: OK.** 1 趋势线笔 (also used as 0014 入场背景) · 2 S 线笔 · 3 回调结束点 · 4 入场K线框 · 5 离场K线框 · 6 入场后演变笔.
   - The ⇧ fallback (alternative B) is not used.
2. **持仓判断点: NO.** Not in Model Review.
3. **⌘Z can restore a draft cleared by Esc: OK**, in Model Review only. The workbench is unchanged.
- The rest of v3 stands: Q / W / E judge · R re-mark entry · S save / file · ⌘Z undo · Esc clear + exit pen (label kept) · Tab overlays · Space / ← → · T / ⇧T · ? · no direction keys.
- The workbench keeps all its current keys.
- Not built yet. The mockup still has the provisional v4 keys (4 入场K, 5 演变笔, 6 离场K) until ZPJ says update it.

## 2026-11-08 — Retire 0-use tools (locked) + build plan (discussion)
**ZPJ: retire (下线), don't fold:**
- 0014 legacy exit-review tools: 关注均线笔, 预警笔, 触发笔, S 锚点, 持仓意图 5–8, 关联事件, 判断备注.
- 0015 旧版总体范围与阶段 (总体范围 / 阶段框 / 阶段关联 / 整段行情讲解).
- The stop tools that appear when a live signal is loaded (入场判断点 / 止损线 / 补充入场点 + 自动止损参考).
- Keep 0014's 持仓判断点 in the **workbench** (16/21 samples use it); only Model Review drops it.
- Not built yet.

**Code facts that shape the build:**
- The workbench has **one chart**: `app.js` ~440 KB, a single global `state.chart` (91 refs), `state.bars`, `state.draft`. Every pen and save path assumes one chart / one draft = one contract + TF.
- Chart lib = lightweight-charts **5.2.1** (`static/vendor/`). It has panes, series markers and price lines; `app.js` uses only `subscribeCrosshairMove` so far.
- Live snapshots (`live_monitor/state/snapshots/*.json`) = micro bars only (320 bars at signal time), with no future and no macro. So reveal / filing needs a new frozen "review dataset".
- The live review is already a **mode inside the workbench** (`loadLiveSignalSnapshot` loads a frozen signal into the main chart and draft).

**Claude's build proposal (pending ZPJ):**
- **Approach A (recommended): Model Review = a mode inside the workbench** (it upgrades today's live-review mode). Not a separate page.
  - The main chart = the timeframe being drawn on; it uses all existing pens, draft and save code unchanged.
  - A new small macro chart sits above it (a second lightweight-charts instance): view-only, decision needle, synced crosshair.
  - **T swaps them**: the macro TF becomes the main chart to draw on. One draft per TF is kept, which matches the workbench's "one sample = one contract + TF" (multi-TF samples are intentional).
  - Why: the workbench's own code does the drawing and saving, so a change in the workbench carries over automatically (ZPJ's wish).
  - ~~Approach B: a separate page + refactoring app.js into multi-chart instances (91 `state.chart` refs)~~ → rejected for now as high-risk.
- New code goes in separate modules per `research-ui/CLAUDE.md` §4.4:
  - `static/model-review.js` (queue, side panel, keymap v3 scoped to this mode), `static/macro-chart.js`, `static/gate-strip.js`.
  - Backend `model_review.py` (+ engine helper moved from `make_mockup.py`).
  - Connected via `window.ResearchUI`, and added to the `server.py` static whitelist.
- **Phases (each small; tests + ZPJ check after each):**
  - **P0 cleanup:**
    - Remove the frontend V2 code (`live-monitor.js` V2 branches, `app.js` `live_snapshot_v2:` branches).
    - Retire the tools listed above.
    - One save path that always links the signal; outcome no longer defaults to success.
  - **P1 paper ledger tab** (read-only from `positions.json`; quick win, low risk).
  - **P2 backend:**
    - Cards API: event dedupe, no results before judging.
    - Gates + re-mark table via run 43 (read-only through `run_strategy_adapter.py`).
    - A frozen review dataset (bars up to "now" when the card opens) used for reveal and for filed samples.
    - Judgments store = an event log (like AES).
    - Filing reuses `store.add_sample` + `bind_strategy_context` + `enrich_sample` with `source: model_review` + signal id + version.
  - **P3 mode shell:** queue replaces the contract list, side panel replaces the right pane. The topbar 📡 button and the 每日审美复核 link become one 模型复盘 entry; the aesthetic routes are kept because `aesthetic/` is still imported.
  - **P4 macro chart** + needle + crosshair sync + T swap.
  - **P5 hide-future / reveal, gate strips** (a strip synced to the timeScale), trade overlays (price lines / markers).
  - **P6 filing rules** (0012 / 0010 / 0013 / 0014 incl. trend pen → entry_background), negatives, keymap v3, ⌘Z restore after Esc.

**Open questions for ZPJ:**
1. Approach A (mode inside the workbench) OK?
2. Where judgments / negatives live: proposed `strategy-research-v2/MR-模型复盘/` (event log per model version).
3. Phase order OK? (P0 → P1 → P2 …)

## 2026-11-08 — ZPJ "ok" to the build plan → P0 built
**Locked:** Approach A (Model Review = a mode inside the workbench, main chart + macro chart + T swap), judgments / negatives in `strategy-research-v2/MR-模型复盘/` (per model version), the frozen "review dataset" for reveal / filing, phase order P0 → P1 → P2 ….

**P0 done (2026-11-08):**
- **(a) Frontend V2 removed.**
  - `static/live-monitor.js`: backend switch, port 8781, CSRF token, engine filters, V2 diagnostics, `updateSavedV2Sample`, `saveCurrentV2`, `switchBackend` all gone.
  - Also dropped the 跨周期穿透 / Tier 1 / Tier 2 filters (all 208 signals were identical under them); kept 全部 / 待复盘 / 虚拟持仓.
  - `static/app.js`: every `live_snapshot_v2` branch, `v2FrozenMaConfig`, `frozenV2MaSeries` and `backend_version` removed (patch script required each snippet to match exactly once).
- **(b) One save path for a loaded live signal.**
  - S (`saveSample`) and the banner button (renamed 「💾 保存当前标注 (S) → <current strategy>」) both go through `saveReviewedSample`. It saves to the strategy open on the right and writes `saved_sample_id` / `reviewed` back to the signal.
  - Outcome: the loader sets 待判断 (`pending`), and `live_monitor_bridge.py` defaults to `pending` instead of `success`. **The bridge change needs ZPJ to restart 8780.**
- **(c) Retire tools — partly done:**
  - Live-mode stop tools (入场判断点 / 止损线 / 补充入场点): `entryMaToolRetired` no longer exempts `activeLiveSignal`. ✅
  - 0015 旧版总体范围与阶段 + 整段行情讲解: hidden in `index.html` (`#evolutionLegacyStages`, `#evolutionNarrativeLabel`). The code still reads old data; 0 samples use it. ✅
  - **0014 legacy exit tools: NOT changed, needs ZPJ's choice.** Finding: in 0014's current mode (all 21 samples are post-entry evolution), 关注均线笔 / 预警笔 / 触发笔 / S 锚点 / 离场均线框 / 持仓意图 5–8 / 关联事件 / 判断备注 are **already hidden** (`renderPostEntryTools`). They only appear for an old-format 0014 sample (none exist) or a **new non-0014 exit-MA strategy** (a whole "legacy exit-MA mode", ~40 test assertions in `tests/test_frontend.cjs` ~1520–1640).
    - Options: (1) leave the dormant mode as is (invisible today); (2) delete the whole legacy exit-MA mode + its tests (bigger, best done when Model Review touches that code).
- **Tests:**
  - `tests/test_frontend.cjs`: the live-signal stop-tool assertions now expect them to stay retired; added static checks for the single save path, no V2 code, and pending outcome.
  - `tests/test_live_monitor_bridge.py`: added `test_saved_live_sample_without_outcome_is_pending_not_success`.
  - **Result: 503 Python tests OK (11 skipped); all `.cjs` pass.** The page loads (capture OK).
- Backups of the pre-P0 files: `$TMPDIR/app.js.before_p0`, `$TMPDIR/live-monitor.js.before_p0` (`/Users/zpjing/Downloads/ProjectAI/ClaudeCodeData/tmp/`).

**Next:** ZPJ restarts 8780 and checks the live panel → then P1 (paper ledger tab).

## 2026-11-08 — P1 built (ZPJ: "暂时没空看，先继续做 P1，届时一起看")
**What:** a 虚拟持仓统计 view. Today it's the **📈 统计 Stats** sub-tab inside 📡 → 虚拟持仓; the Model Review mode will reuse the same module later.
- Backend `live_monitor_bridge.get_ledger()` + route `GET /api/live-monitor/ledger`.
  - Returns **every** ledger trade (the summary only sends the latest 50 closed), normalized, with the ledger's own `ret_r` and the model version from `live_monitor/config.json`.
  - Read-only.
- Frontend `static/paper-ledger.js` (`window.PaperLedgerUI`, also `module.exports` for tests): pure `filterRows / stats / groupStats / equity` + `render(container, data, {onOpen})`.
  - Filters: direction / status / TF pair / symbol.
  - Cards: trades, open, closed, win rate, avg R, sum R, **max drawdown**.
  - An R equity curve by exit time; tables by direction / TF pair / micro TF / symbol / exit reason.
  - A trade list with 看图 → opens the signal.
  - Bilingual labels.
- `live-monitor.js`: the stats sub-tab loads the ledger lazily; a summary refresh clears the cache.
- `index.html`: `paper-ledger.js?v=20261108_v1` loads before `live-monitor.js?v=20261108_v7`. `server.py` static whitelist has `/paper-ledger.js`. `styles.css`: `.pl-*` styles. `research-ui/CLAUDE.md` file list updated.
- Tests:
  - New `tests/test_paper_ledger.cjs` (stats math, equity / drawdown, filters, render, wiring).
  - New `test_ledger_returns_every_trade_with_ledger_r` in `tests/test_live_monitor_bridge.py`.
  - **504 Python OK (11 skipped), all `.cjs` pass.**
- **Numbers on the real ledger (2026-11-08 read, as-is paper ledger):** 208 trades (4 open / 204 closed), win 30.4%, avg +0.17R, sum +35.00R, **max drawdown −37.92R**. Same splits as the mockup (short +0.43R avg over 155, long −0.65R over 49).
- Preview (no server needed): `research-ui/runtime/artifacts/ledger_preview.html` (+ `.png`).
- **ZPJ must restart 8780** for both P0's bridge change and P1's new route / static file. Until then the stats tab shows a read error.

**Next:** P2 (Model Review backend). Waiting for ZPJ to look at P0 + P1 first.

## 2026-11-08 — P2 built (ZPJ: "ok", go on with P2)
**Important finding: the live monitor switched engines today.**
- `live_monitor/config.json` was changed 2026-11-08 13:27 (not by Claude) to **run 46** = `2026-11-08_46_回测引擎Bug清洗与跨级别叠单及全历史形态事件研究_antigravity`, exit **X2_dual_scale_ma20**.
- The monitor state was rebuilt: now 197 signals → 172 events (25 multi-pair).
- Ledger now: 197 trades, 192 closed, win 34.4%, avg +0.115R, sum +22.01R (the P1 run 43 numbers above are superseded).
- Run 46 = run 43's base entry layers + extra layers (minimal 3-param 5MA, M35 unlock); its own `generate_signals_v46` / `simulate_exit_v46`.
- There is also a `runs/2026-11-08_47_run46_reverify_full_universe_claude` from another Claude session (not touched).
- ⇒ **The model version comes from each signal's own `metrics` (strategy_run / entry / filter / exit / position modes), not from the current config**, so older and newer signals are recorded under their own version folder.

**Built:**
- `research-ui/model_review_engine.py`:
  - Loads the signal's run module read-only via `live_monitor/run_strategy_adapter.py`.
  - `PairEngine.gates()` = run 43's 9 base entry layers per bar (same thresholds); `PairEngine.simulate()` = the run's own exit simulator for any entry bar.
  - `signal_engine()` = the engine from the signal's metrics.
- `research-ui/model_review.py` (`ModelReview`):
  - **Live events** merged by symbol + micro bar + side.
  - **Card freeze** on first open: immutable review datasets via `live_market_snapshots.put_snapshot` (`tianqin_live_chart:<sha256>`).
    - Micro = 1200 bars before + up to 60 after the trigger; each macro TF = 600 before + bars up to the micro window end.
    - Plus gate strips (300 bars), gates at the trigger + raw values, a re-mark table (trigger −100 … +48: exit time / price / R / reason / stop / 1R), and the model trade (= ledger numbers; re-simulated only if the ledger never took the signal).
    - A card whose ledger trade was open is refrozen once the trade closes (unless something was already filed).
  - **Blind:** before judging, bars after the decision bar are cut (micro at the trigger, macro at the last closed bar); model trade and re-mark table hidden; the list shows no results.
  - **Judgments** = an append-only `judgments.jsonl` (label good / bad / soso, reasons, note, `remark_entry_time` limited to the re-mark range, `changed_after_reveal`). Latest wins.
  - **Filing:** needs a judgment; each sample must sit on one of the card's frozen datasets (same contract / TF). Goes through the normal `bind_strategy_context` → `enrich_sample` → `store.add_sample`. Outcome defaults to `pending`, `ma_config` defaults to the strategy's MAs. A **server-set `model_review` provenance** (card id, version, signal ids, label, filed_at; a client-sent one is dropped). Logged in `filings.jsonl`.
  - **Negatives:** latest label Bad with no better entry, across versions.
  - Storage: `strategy-research-v2/MR-模型复盘/<version_id>/{cards/, judgments.jsonl, filings.jsonl}`. Nothing is written there until ZPJ uses it.
- **Routes** (`server.py`, need a restart):
  - `GET /api/model-review/cards`, `GET /api/model-review/cards/<id>`, `GET /api/model-review/negatives`.
  - `POST /api/model-review/cards/<id>/judgment`, `POST /api/model-review/cards/<id>/file`.
- **Checks:**
  - 25 random cards: **25/25 closed ledger trades = run 46 re-simulation (≤ 0.02R)**.
  - Run 43 base layers all pass at the trigger on 19/25. The other 6 come in through run 46's added layers, so the card carries `gate_scope: run43_base_layers` + `gates_verified`.
  - The end-to-end smoke test (temp research root) passed: blind → judge → reveal → file → `filed` status → foreign dataset rejected → negatives.
- **Tests:** new `tests/test_model_review.py` (7 tests). **Full suite: 511 OK (11 skipped), all `.cjs` pass.**
- Side effect: review datasets are cached in `runtime/state/tianqin-live-market/chart-snapshots/` (git-ignored, content-addressed, ~26 MB after tests/smoke). Filed samples keep their own copy of the bars (`dataset_snapshot`), so the cache only matters for reopening cards.

**Open points for later phases:**
- History / Batches sources not built yet (live only).
- Gate strips for run 46's extra layers need the run to expose per-bar layer diagnostics. A request for the run author, or Claude mirrors them later.
- Next = P3 (mode shell in the workbench) — waiting for ZPJ's go.

## 2026-11-08 — P3 built (ZPJ: "ok")
**Entry:** the topbar 「每日审美复核」 link is replaced by **🧭 模型复盘** (badge = events still to judge). `/aesthetic.html` still works by URL. `http://127.0.0.1:8780/#model-review` opens straight into the mode.
- 📡 实时信号复盘 is **kept for now**; it goes away once Model Review covers filing (P6).

**In the mode** (`static/model-review.js`, `window.ModelReviewUI`):
- **Left:** the queue replaces the contract list.
  - Direction 全部 / 多 / 空 and status 未判 / 已判 / 已存 / 全部 segments with counts; symbol and TF-pair selects.
  - Rows grouped by date: time, name, 多 / 空, the merged TF pairs (e.g. 60m·120m → 10m), label dot, ✓ when filed, R only after judging.
  - The current card stays listed after judging until you move on. The list refreshes every 5 min.
- **Middle:** the workbench's **own chart and pens**; the card's frozen dataset loads blind.
  - A banner shows name / TF / side / trigger / 盲判中 or 已揭晓, plus an exit button.
  - Hidden in the mode: TF row, period status, 随机150根 / 跳日期, 📡 panel. Pens 1/2/3 use STR-V2-0012 (selected automatically if present).
- **Right:** the judgment panel replaces the right pane.
  - 好 / 差 / 一般 → POST judgment → the chart reloads the same dataset with the later bars, **keeping pens drawn before judging** (`keepDraft`).
  - Reason chips for Good / Bad (each tagged with its run layer) + custom reasons (saved in this browser's localStorage); a note (saved on change).
  - The gate table at the trigger (run 43 base layers, with the "not all base layers pass" warning); after judging, the model trade (ledger R, exit reason, entry → exit, 1R, bars held, source).
  - Next → the next card to judge.

**`app.js` hooks** (patch script; backup `$TMPDIR/app.js.before_p3`):
- `loadModelReviewCard(card, dataset, {strategyId, keepDraft})`, `exitModelReviewCard()` (reloads normal data for the contract), `ResearchUI.modelReviewCard()`.
- `liveRefreshBlocked` includes `state.modelReviewCard`, so live bars never replace a frozen card.
- `saveSample` inside the mode hands over to `ModelReviewUI.fileFromWorkbench()`. For now it only shows "存入策略下一阶段接上", so S can't save an unjudged sample without provenance.
- Switching timeframe leaves the card.
- Esc keeps the workbench behavior (clears the draft).

**Files:**
- New: `static/model-review.js`, `tests/test_model_review_frontend.cjs`.
- Changed: `static/app.js`, `static/index.html` (app.js `?v=20261108_v7`, model-review.js `?v=20261108_v1`), `static/styles.css` (`.mr-*`), `server.py` (whitelist `/model-review.js`), `tests/test_frontend.cjs` (save-path regex now includes the mode check), `research-ui/CLAUDE.md`.

**Tests:** 511 Python OK (11 skipped), all `.cjs` pass. The new frontend test drives the module with a fake DOM / API: blind open → judge → reveal with `keepDraft` → filters → exit.
**Not yet seen in a real browser:** the sandbox only allows 8780; a temporary 8791 server couldn't be reached and was stopped. **ZPJ must restart 8780** (P0–P3 backend + static whitelist), then open 🧭 模型复盘.

**Next phases:** P4 macro chart (+ needle, crosshair sync, T swap) → P5 gate strips under the chart + trade overlays → P6 filing (S), keymap v3, ⌘Z after Esc, retire 📡.

## 2026-11-08 evening — the monitor is now run 48 (ZPJ pointed it out)
- `live_monitor/config.json` changed 17:44 (not by Claude) → **run 48** = `2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity`, entry `D3_Minimal_Combo`, exit `X2_stag48_unlim_runner`, Safe_Pyramiding, hold 48.
- State rebuilt 17:49: 200 signals → 179 events, all run 48. Ledger: 200 trades, 191 closed, win 39.3%, sum +56.41R. The run 46 and run 43 numbers above are superseded.
- **Model Review handles it automatically** (version per signal): 25 random run 48 cards → **22/22 closed ledger trades = run 48 re-simulation**; run 43 base layers fully pass at the trigger on 19/25 (the rest enter through run 48's added layers).
- Engine changes keep happening (43 → 46 → 48 within two days). That's why the version comes from each signal; judgments are stored per version folder.

## 2026-11-08 evening — chart overlay in 🧭 + mockup links (ZPJ: "ok go")
**ZPJ's points and the answers:**
1. 📡 shows the entry point, MA highlights and (when closed) the exit point; the mockup and 🧭 didn't.
   - → **Built in the workbench 🧭 mode (moved up from P5).**
2. The mockup should jump to the signal review. → **Done:** links into the workbench.
3. Why a snapshot? The mockup was an offline design draft made before the backend existed.
   - **Decision:** the mockup is a design reference only, **not kept in sync**; the real page = workbench 🧭.

**Overlay (`app.js` `modelReviewOverlay`, drawn on the annotation layer; backup of the pre-patch file not needed — patch script `$TMPDIR/patch_overlay_app.py`):**
- **While blind:**
  - The model's MA highlights: the signal's own prefilled-draft segments, drawn **dashed** on the MAs (blue = trend_context, orange = pullback_end_evidence). They are **not** put into the draft, so never counted as ZPJ's pens.
  - ⚡ 模型入场 @ price (red line + dot).
  - **Red dashed initial stop with 1R** (known at the decision bar).
- **After judging:** 🏁 离场 <reason> ±R (purple), the stop line ends at the exit; an open trade shows 持仓中 ±R.
- Backend: events carry `machine_pens` (from `prefilled_sample_draft.ma_segments`); the card always returns `entry` {time, price, stop0, risk} (decision-time info). `model` (exit) stays hidden until judged.

**Deep link:** `#model-review/<card id>` opens the mode at that card (also on `hashchange`). A card not in the current list shows "不在当前监控列表里（监控可能已换版本）".

**Mockup:**
- Rebuilt on run 48 data: 33 live events (last 3 days), 8 history, 3 batches, 200 ledger rows; 28/28 closed trades match the engine.
- Every live card has "Open this card in the workbench →", the header "Open the workbench Model Review →", and ledger rows "Workbench 工作台 →".
- Card ids come from `model_review.card_id_for` (same as the workbench).
- Stale "run 43" labels were made engine-generic (the remaining ones correctly describe the run 43 base-layer strips).

**Files:**
- `research-ui/model_review.py`, `research-ui/static/app.js` (`?v=20261108_v8`), `research-ui/static/model-review.js` (`?v=20261108_v2`), `research-ui/static/styles.css`, `research-ui/static/index.html`.
- Tests: `tests/test_model_review.py` (blind card returns entry / stop / machine pens, no exit), `tests/test_frontend.cjs` (overlay runs: blind vs revealed), `tests/test_model_review_frontend.cjs` (exports, deep link).
- Mockup `make_mockup.py` / `template.html` / `model_review_mockup.html` / `README.md`.
- **511 Python OK (11 skipped), all `.cjs` pass.**
- Needs the **8780 restart** to show.

## 2026-11-08 night — P4 built: second chart + T swap (ZPJ: "继续先 go")
**New `static/macro-chart.js` (`window.MacroChartUI`):**
- A second, view-only lightweight-charts instance in a panel under the 🧭 banner (`#modelReviewMacro`, 220 px).
- Same candles and the workbench's 11 MAs (via `ResearchUI.MAS` + `displaySma`).
- A **red dashed decision needle** inside the still-forming macro bar (position = last closed bar + fraction of the bar elapsed at the decision).
- **Crosshair synced both ways:**
  - main → small: the bar that contains the hovered time;
  - small → main: the first main bar at or after the hovered bar's open.
  - Only real mouse moves are forwarded (`sourceEvent`), so the charts never echo.
- Blind like the main chart: the macro dataset from the API stops at the last closed bar until the card is judged.

**`model-review.js`:**
- **TF chips** when several pairs fired (60m ✓ / 120m ✓).
- **⇅ Swap (T)**: the small chart's TF becomes the main chart so pens can draw on it; **each TF keeps its own draft** (stored in `state.drafts`, restored on swap back).
  - The ⚡ entry / stop / exit overlay and the dashed model highlights are drawn only when the trigger (micro) TF is the main chart.
- **Collapse (⇧T).** The banner shows "主图 = 60m (T 换回)" while swapped.
- Reveal reloads the current main chart (keepDraft) and redraws the small chart with its later bars.
- T is ignored while typing; T is unused elsewhere in the workbench.

**`app.js` hooks** (patch `$TMPDIR/patch_p4_app.py`, backup `$TMPDIR/app.js.before_p4`):
- The main crosshair is forwarded to the macro chart; `loadModelReviewCard` takes `opts.draft` (that TF's saved draft) and `opts.overlay`.
- Exports `mainChart / mainCandle / mainBars / modelReviewDraft / timeLabel`.

**Files:**
- New: `static/macro-chart.js`, `tests/test_macro_chart.cjs`.
- Changed: `static/model-review.js` (`?v=20261108_v3`), `static/app.js` (`?v=20261108_v9`), `static/index.html`, `static/styles.css`, `server.py` (whitelist `/macro-chart.js`), `tests/test_model_review_frontend.cjs` (swap / per-TF drafts / T keys), `research-ui/CLAUDE.md`.
- Checked that the vendored lightweight-charts 5.2.1 has every API used (`logicalToCoordinate`, `setCrosshairPosition`, `clearCrosshairPosition`, `subscribeVisibleLogicalRangeChange`, `removeSeries`, `LineSeries`, crosshair `sourceEvent`).
- **Tests: 511 Python OK (11 skipped), all `.cjs` pass.** Not seen in a real browser yet (needs the 8780 restart).

**Next:** P5 = gate strips under the main chart (the overlay part of P5 is already done) → P6 = filing (S) per TF draft, keymap v3, ⌘Z after Esc, retire 📡.

## 2026-11-08 late night — ZPJ looked at the real 🧭 page; fixes + P5 built
**ZPJ:**
- The workbench UI is far from the mockup.
- MA highlights should copy 实时信号复盘; the mockup's highlight colors are wrong.
- "P5 你做吧".

**Found on the real page and fixed (screenshots in `research-ui/runtime/artifacts/wb_mr_*.png`):**
1. **Wrong strategy / pens:** the 🧭 deep link raced the workbench's start-up, which re-selected the remembered strategy (K-好K), so only "入场K线" showed.
   - → `app.js` sets `state.initialized` after start-up (`ResearchUI.isReady()`); `model-review.js` `waitReady()` before entering.
   - Now opens on **STR-V2-0012** with pens 趋势线笔 (1) / S 线笔 (2) / 回调结束点 (3).
2. **The queue's direction / status filter buttons were invisible:** `overflow:hidden` children collapsed to 0 in the flex column. → `flex-shrink:0`.
3. **MA highlights now copy 实时信号复盘:** the signal's prefilled pens load into the draft (`modelReviewPrefill`: trend_context / pullback_end_evidence pens + 回调结束点 at the trigger). They are drawn in the workbench's own MA colors and are editable.
   - ~~The dashed role-colored "machine pen" overlay~~ is **abandoned** (removed).
   - Only on the trigger TF; a swapped-in macro TF starts empty.
4. Overlay labels (模型入场 / 初始止损 / 离场) **flip to the left near the right edge** and moved below the "显示已标注 (Tab)" box.
5. **The macro needle was at the far left:** this lightweight-charts build returns 0 for a fractional logical index → the needle = bar i's x + (0.5 + frac) × bar spacing. Re-placed after layout (rAF + 150 ms).
6. **Real bug — times were 8 hours late in 🧭 and the mockup.**
   - Bar `time` = Beijing wall-clock stored as UTC seconds (bar 1794005100 = 22:45, source_time 22:45+08:00).
   - `model_review.py` `trigger_dt`, `model-review.js` (queue time / date, banner, exit time) and the mockup (`make_mockup.fmt`, template `fmtT`) all added +8h.
   - Now formatted as UTC; the frontend derives display times from `signal_time`, so this works **without a restart**; the backend `trigger_dt` is corrected after the next restart.
   - Example card: trigger **2026-11-06 21:00** (was shown 11-07 05:00), decision 22:00.
   - A regression test was added (queue shows 22:13 for 1700000000).

**P5 built:** gate strips under the main chart (`#modelReviewGates`, drawn by `ModelReviewUI.drawGates`).
- One row per run 43 base layer + "全部通过", one cell per micro bar from `gate_start_time` to the trigger.
- Cells are aligned with the main chart's own time axis (`timeToCoordinate`, bar spacing) and redraw on scroll / zoom (called from the overlay redraw, rAF-throttled).
- Blue = pass, grey = fail; the trigger bar is outlined; labels sit in the price-scale column with the rule on hover.
- Shown only when the trigger TF is the main chart. The header warns when a signal entered through a newer run's layer.

**Files:**
- `static/app.js` (`?v=20261108_v10`, backup `$TMPDIR/app.js.before_p5`, patch `$TMPDIR/patch_p5_app.py`), `static/model-review.js` (`?v=20261108_v5`), `static/macro-chart.js` (`?v=20261108_v2`), `static/index.html`, `static/styles.css`, `model_review.py`.
- Tests: `tests/test_frontend.cjs`, `tests/test_model_review_frontend.cjs`, `tests/test_macro_chart.cjs`.
- Mockup `make_mockup.py` + `template.html` (rebuilt).
- **511 Python OK (11 skipped), all `.cjs` pass.**
- Static-only changes are live after a browser refresh. `model_review.py` (`trigger_dt`) takes effect on the next restart; not needed for display.

## 2026-11-09 — P6 built (ZPJ: "ok go")
**Keymap v3 in 🧭** (`model-review.js` `onKey`, registered in the **capture phase** so it runs before the workbench's own keys; inactive while typing):
- Q 好 / W 差 / E 一般 (W/E no longer reach the workbench's long/short key).
- 4 入场K线框; 5 离场K线框 and 6 入场后演变笔 only after judging; R = re-mark entry (click a bar).
- Space = next unjudged; ← → / ↑ ↓ = previous / next; T / ⇧T = swap / collapse; ? = key help (also the "? 快捷键" button in the banner).
- Stay the workbench's own: 1 / 2 / 3 pens, S (the workbench save hands over to Model Review filing), Tab, Esc (clears the draft), ⌘Z.
- **Esc → ⌘Z restore:** Esc backs the draft up; ⌘Z brings it back when the workbench has cleared it (Model Review only).

**Pens 4 / 5 / 6 on any strategy inside the mode:**
- `app.js` `startModelReviewPen` → entry-candles / exit-candles / ma-brush with role `post_entry_evolution` (the brush keeps that role only in the mode).
- They are also buttons in the "Your marks" box (5 / 6 disabled until judged).

**R = your entry:**
- Click a trigger-TF bar → saved with the judgment (`remark_entry_time`).
- Drawn as a black dashed line "你的入场"; after reveal "你的离场 ±R" from the run's own exit table.
- The side panel shows your entry R, and your exit R from the exit K box's last-bar close, vs the engine exit.

**"Your marks"** lists each TF draft (trend / S / evolution pens, 回调结束点, entry / exit K boxes, your entry with "清除"). It refreshes when you draw, but not while you're typing in the panel.

**Filing (S / 存入所选), per TF draft, nothing ticked by default:**
- trend / S pens + 回调结束点 → **0012**; entry K box + entry_time → **0010**; exit K box + exit_time → **0013**.
- post-entry evolution pens + **演变状态 (required)** + optionally the trend pens as `entry_background` → **0014**.
- All on the card's frozen dataset, outcome `pending`, the card note as the sample note.
- The server adds the `model_review` provenance.
- Strategy ids come from `/api/strategies` (preferred 0012 / 0010 / 0013; 0014 is required by the store for post-entry evolution).
- **A probe filing all 4 kinds on a temp store succeeded** (0014 must really be STR-V2-0014).
- **Negative rule:** judged Bad with no re-marked entry → never filed into an entry strategy. Enforced in the UI and now **also on the server** (`model_review.file`, test added).

**Retired 📡:**
- The topbar button is hidden (`#liveMonitorToggleBtn hidden`); its paper-ledger statistics moved into 🧭 (**📈 虚拟持仓** in the queue header; "看图" opens that signal's card).
- `live-monitor.js` is still loaded (not deleted yet).

**Files:**
- `static/app.js` (`?v=20261109_v11`; backup `$TMPDIR/app.js.before_p6`, patch `$TMPDIR/patch_p6_app.py`), `static/model-review.js` (`?v=20261109_v7`), `static/index.html`, `static/styles.css`, `model_review.py`.
- Tests: `tests/test_model_review.py` (+ negative test), `tests/test_model_review_frontend.cjs` (keys, R, Esc / ⌘Z, filing payloads, negative block).
- **512 Python OK (11 skipped), all `.cjs` pass.**
- The page was checked by screenshot (`runtime/artifacts/wb_mr_p6b.png`). Drawing with 4/5/6, the R click and a real filing were **not** clicked through in a real browser (the sandbox screenshot tool can't click) → ZPJ to try once.
- The server-side negative guard needs a restart; everything else is static.

## 2026-11-09 — ZPJ feedback round after P6
1. **Macro decision line not through the middle of a bar.**
   - New rule (both the workbench `macro-chart.js` and the mockup): the needle runs through **the middle of the macro bar that contains the trigger bar**. If that bar isn't drawn yet (forming, hidden while blind), it goes in that bar's slot.
   - The mockup's micro needle is also mid-bar now (like the workbench's ⚡ entry line).
2. **The price axis couldn't be stretched while a pen was on.**
   - Workbench: the drawing handlers on `#chart` swallowed every pointer-down. Now `overChartAxis()` lets presses right of the pane (the price scale) go to the chart in all three handlers (box / stop / MA brush). A test was added.
   - Mockup: drag on the right price axis = stretch / compress (yScale; down = compress like the workbench); double-click = reset; works with a pen on; candles and MAs are clipped to the price area.
   - **ZPJ asked whether the mockup follows workbench changes: no.** It's a separate offline file with its own drawing code; it was updated by hand this time.
3. **The paper-ledger panel was cut off.**
   - **Queue rows now show each card's paper-ledger position:** 持仓 ±x.xx% / 已平 ±x.xx% / 未入账 (the % is the ledger's entry → exit or last price; R and the exit reason on hover).
   - There's a summary line (持 / 平 / 胜率 / 合计 R) and a position filter (全部 / 持仓中 / 已平 / 未入账).
   - A checkbox **"显示虚拟持仓 / 盈亏"** (default on, per ZPJ) — this shows results before judging, so turn it off for blind calls.
   - ~~The squeezed ledger panel inside the review~~ is abandoned.
4. **ZPJ (mid-turn): open the mockup-style dashboard as its own page.**
   - → **📈 虚拟持仓** in the queue header opens a **full-page dashboard** (`#modelReviewLedgerPage`, fixed over the workspace): the same content as the mockup's Paper ledger tab, larger.
   - Esc or ✕ returns to the review; 看图 opens that card. Deep link `http://127.0.0.1:8780/#paper-ledger`.
   - Current ledger (run 48, read 2026-11-09): 200 trades / 191 closed, win 39.3%, avg +0.30R, sum +56.41R, max drawdown −9.76R.

**Side notes:**
- The strategy chip counts rose (0012 297, 0010 119, 0013 41, 0014 22) from ZPJ's own hand-drawn samples today 04:54–05:13 (normal datasets, no `model_review` tag), not from Claude.
- Claude's real-server screenshots froze 15 cards under `strategy-research-v2/MR-模型复盘/run48_…/cards/` (no judgments / filings; harmless).

**Files:**
- `static/app.js` (`?v=20261109_v13`, patch `$TMPDIR/patch_axis_app.py`), `static/macro-chart.js` (`?v=20261109_v3`), `static/model-review.js` (`?v=20261109_v10`), `static/index.html`, `static/styles.css`.
- Tests: `tests/test_macro_chart.cjs`, `tests/test_model_review_frontend.cjs`, `tests/test_frontend.cjs`.
- Mockup `template.html` (patch `$TMPDIR/patch_mockup_axis.py`) + rebuilt `model_review_mockup.html`.
- **512 Python OK (11 skipped), all `.cjs` pass.** All static: a browser refresh shows it.

## 2026-11-09 — fix: MAs follow the axis drag; pan while a tool is on (ZPJ: "fix it")
1. **Bug: with a tool on, dragging the price axis moved the candles and pen highlights but not the MAs.**
   - Cause: the workbench draws MAs as its own SVG layer (`#maLayer`). With a tool on, nothing redrew that layer during the drag (only the crosshair redraw, which skips MAs).
   - Fix: any **pressed** move on the chart (axis drag or pan) now redraws all overlays, MA layer included, with or without a tool on. Hover moves with a tool on still don't redraw.
2. **With a tool on, a left/right drag didn't pan the chart.**
   - Workbench: drag-panning stays on while a tool is selected. Each drawing press blocks the chart by itself:
     - **MA pens (1 / 2 / 6):** a press near an MA draws; a press away from every MA now **pans** (the old "请在可见均线约 8 像素内按下" toast is gone).
     - **Point tools (3 回调结束点, etc.):** a click still drops the point; a press that moves >5px is a pan and drops nothing.
     - **Box tools (4 / 5) and the stop line:** drag still draws; no pan from those (the drag is the gesture). Wheel scrolling stays off with a tool on (unchanged earlier rule); wheel zoom works.
   - Mockup: the same — MA pens pan when pressed away from every MA; the point pen drops on release and pans if dragged.
- Files: `research-ui/static/app.js` (`?v=20261109_v14`, patch `$TMPDIR/patch_pan2_app.py`), `research-ui/static/index.html`, `research-ui/tests/test_frontend.cjs` (pan / redraw / no-point-after-pan tests); mockup `template.html` + `model_review_mockup.html` (patched in place, data not rebuilt; patch `$TMPDIR/patch_mockup_pan.py`).
- **512 Python OK (11 skipped), all `.cjs` pass.** Static only: refresh the browser.

## 2026-11-09 — macro line off the chart; drop 浏览模式 strip; taller macro chart (ZPJ: "fix it")
1. **Macro decision line sat off the candles** (mockup card 沪镍 多 120m → 30m 21:00).
   - Cause: the 120m bar that holds the 21:00 trigger is still forming at the decision (21:30), so it's hidden while blind. The old rule put the line in that empty hidden slot, to the right of the last visible bar (14:00).
   - **New rule (mockup + workbench `macro-chart.js`):** the line runs through the middle of the macro bar that contains the trigger bar; **if that bar is still hidden, through the last visible macro bar** (the one the decision reads). After reveal it moves onto the containing bar. ~~Empty-slot rule~~ abandoned.
2. **Workbench: the 浏览模式 strip under the chart is gone.** 清除框线 / 撤销标注（⌘Z）/ 退出当前工具 now sit at the right end of the pen row (趋势线笔 / S 线笔 / 回调结束点…). Applies to the whole workbench, not only Model Review. (The hidden `#modeText` stays in the DOM for the code.)
3. **Model Review: taller macro chart** (`height: clamp(240px, 34vh, 380px)`, ≈300px on a 900px-tall window, was 220px). The strip between the two charts is compact: one-line contract / price / strategy chips (the "Tianqin + tianqin_live" caption hidden), thinner MA legend row.
- Files: `research-ui/static/macro-chart.js` (`?v=20261109_v4`), `research-ui/static/index.html`, `research-ui/static/styles.css` (`?v=20261109_v7`), `research-ui/tests/test_macro_chart.cjs`; mockup `template.html` + `model_review_mockup.html` (patched in place).
- **512 Python OK (11 skipped), all `.cjs` pass.** Static only: refresh the browser.

## 2026-11-09 — blind judging dropped (ZPJ decision)
- **ZPJ:** "mockup 还是不要遮挡后续走势，直接用实时后续行情走势 — 我自己操作是亏钱的，让我看好还是不好，我的判断肯定不准。"
- **Locked:** every card shows the later bars, the model trade (entry / stop / exit / R) and filing at once. ~~Blind judging (later bars hidden until Q / W / E)~~ is **abandoned**.
- **What the page is for now:** study what the model's winners vs losers looked like, then mark and file it. The referee is the measured result (ledger R), not ZPJ's gut call.
- **What changed (workbench + mockup):**
  - *(Superseded later the same day by another agent: Good/Bad/So-so is gone; the only marks are 疑问 / 清除 — see "Current baseline" below.)* Q / W / E is now an **optional rating** (未评 / 已评). Filing (S) no longer needs one; the sample's `model_review.label` is then `null`. The negative rule stays: rated Bad with no better entry (R) → not filed into an entry strategy.
  - Queue: R / result shows at once; the default filter is 全部 (was 未判); Space = next card in the list (was next unrated).
  - Pens 5 / 6 and R work right away. The "Blind / Revealed" badge, "Judge first" box and "想盲判" hints are gone.
  - **Open trades follow the market:** an open-trade card refreezes every 5 minutes (`REFREEZE_OPEN_SEC = 300`, like the monitor's cadence), unless already filed. A closed trade's card stays frozen. A refreeze gives the card new dataset ids; the old ids are kept in the card's `prior_datasets`, so pens drawn before the refresh still file.
  - The macro decision line now always sits on the bar that contains the trigger (it's always drawn).
- Files: `research-ui/model_review.py` (**needs an 8780 restart**), `research-ui/static/model-review.js` (`?v=20261109_v11`), `research-ui/static/paper-ledger.js` (`?v=20261109_v2`), `research-ui/static/index.html`, `research-ui/tests/test_model_review.py`, `research-ui/tests/test_model_review_frontend.cjs`; mockup `template.html` + `model_review_mockup.html` (patched in place) + `README.md`.
- **513 Python OK (11 skipped), all `.cjs` pass.**

## 2026-11-09 — later bars: how many, and a card stuck at 3 (ZPJ asked)
- **How many later bars:** up to **60** trigger-TF bars (`MICRO_AFTER = 60`, workbench `model_review.py` and mockup `make_mockup.py`); fewer when the data doesn't reach that far yet. Mockup live cards: 1–60 (median 30); history: 60; batches: 59–60. The macro chart goes up to the time of the last trigger-TF bar shown.
- ~~60 later bars~~ → ~~120 (ZPJ: ok, 2026-11-09)~~ → now **180, stretched to the exit + 20 bars** (another agent; a 157-bar hold existed). Why: run 48 exits with `X2_stag48_unlim_runner` (no hold limit); 4 of 200 ledger trades held more than 60 bars (max **111**), so their exits fell off the chart.
  - Workbench `research-ui/model_review.py` `MICRO_AFTER = 120`: existing cards hold fewer than 120 later bars, so they refreeze and grow on their own (needs the 8780 restart).
  - Mockup `make_mockup.py` `MICRO_AFTER = 120`, rebuilt (4.2 MB): live 41 cards with 6–120 later bars (median 46), history 8 with 120, batches 3 with 74–120. Checks: 35/35 closed live trades match the re-simulation (6 open); run 43 base-layer gates pass on 36/41 live and 3/8 history trigger bars. README updated.
  - If a hold ever exceeds 120, extend the window to the ledger's actual `bars_held`.
- **Bug: 沪镍 60m long, trigger 11-06 21:00 (120m → 60m) showed only 3 later bars.**
  - The trade was stopped out after 1 bar (−1.00R, `sl_normal`). The card was frozen 11-09 10:38 with bars only up to Sat 00:00 (Friday night session; the weekend follows).
  - Closed-trade cards were never refrozen, so it stayed stuck.
  - **Fix:** a card now refreezes every 5 min (`REFREEZE_SEC = 300`) while it has fewer than `MICRO_AFTER` later bars **or** its trade is open (cards record `micro.bars_after`). A filed card stays as filed; a full, closed card stays frozen.
  - Checked on the real card: it now has 8 later bars (Fri 22:00 / 23:00 / Sat 00:00, Mon 09:00–14:00). It re-grows on its own as Monday trades.
- Files: `research-ui/model_review.py` (needs an 8780 restart for the other cards), `research-ui/tests/test_model_review.py`. **513 Python OK (11 skipped).**

## 2026-11-09 — timeframe shown on the charts (ZPJ: the trigger chart showed no timeframe)
- **Mockup:** each chart has a faint watermark in its top-left corner ("60m 小周期 trigger TF", "120m 大周期 macro"). Patched `template.html` + `model_review_mockup.html` in place.
- **Workbench Model Review:** a blue tag at the left of the MA legend, above the main chart: "Micro 60m 小周期". After T it reads "Macro 120m 大周期（T 换回）". (Before, the only TF on screen was in the top banner.) The legend row no longer gets pushed up over the contract row.
- Files: `research-ui/static/model-review.js` (`?v=20261109_v13`), `research-ui/static/index.html`, `research-ui/static/styles.css` (`?v=20261109_v9`). All `.cjs` pass. Static only: refresh.

## 2026-11-09 — CURRENT BASELINE: build on the current version (ZPJ: "mockup 刚才有修改，后续的功能开发，在当前版本的基础上开发")
- **"mockup" = the workbench 模型复盘 page** (`#model-review`); the name is kept on purpose. The offline file in `e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/` is a design reference only and is now **behind** (still Good/Bad/So-so, 120 bars).
- Another agent (antigravity) reworked the page 02:35–04:58 PST on 11-09, on top of Claude's changes. What it holds now:
  - Marks: **疑问 (question) / 清除 (clear)** only; W/E keys removed; old good/bad/soso records are read-only. Server: `WRITE_LABELS = ("question", "clear")`.
  - Later bars: `MICRO_AFTER = 180`, stretched to the exit + 20 bars; `📍看离场 / 📍看入场` buttons; an edge hint when the exit is off-screen.
  - Near-miss records (one gate short; first bar of a run only; bars while the model is in position are marked 🔒 and not counted as opportunity cost).
  - Cohort stats per structure bucket (only trades closed before the decision), incl. 逆大河 × is_surge buckets.
  - Hypothesis registry `strategy-research-v2/MR-模型复盘/hypotheses.json` (falsified / candidate / validated / merged).
  - P0 fix in `live_monitor/run_strategy_adapter.py`: the exit timestamp took the previous trade's bar. Unified ledger after the fix: **298 trades / +41.83R** (was an inflated 437 / +78.76R); per-pair 471 / +74.35R unchanged.
  - Their notes: `shotcut/conversations/2026-11-09_模型复盘定位重构与疑问驱动全品种验证_49.md` (only section 八 is in the file) and the top entry of `行情标注研究界面_需求.md`.
- Claude's earlier fixes all survived (pan while drawing, axis stretch, 浏览模式 strip gone, taller macro chart, TF tag, refresh-until-full).
- **Baseline check (11-09): 515 Python OK (11 skipped), all `.cjs` pass.** `tests/test_model_review.py` changed again right after, so the other agent may still be working.
- **Working rule from now on:** before any change, read the latest files (never old `$TMPDIR` patch scripts / backups), check what changed since Claude's last edit, run the tests for a baseline, then patch in place.

## 2026-11-09 — option group, queue search, compact panels, return % on the ledger (ZPJ, 4 asks)
1. **Contract list: 天勤期权 group at the bottom.** ZPJ downloaded `SHFE.sn2612P350000` (tin put, strike 350000; 1m / 3m / 5m, 11-04 → 11-09). It had landed in 天勤指数 because the front end only knew futures / index. Now `series_kind: option_contract` (or a symbol like `SHFE.sn2612P350000` / `DCE.m2701-C-3000`) → its own **天勤期权** section, always last. `app.js`.
2. **模型复盘 queue: search box above "All symbols"** (matches code, name, TF pair, trigger TF, 多/空). Typing only refreshes the rows, so focus and Chinese input aren't interrupted.
3. **Compact:** right panel (one-line full-width Bookmark button, smaller gaps / padding / chips, 2-row note box, save button tucked under it; Cohort moved up ~100px) and queue rows (~49px → ~36px, long names end with …).
4. **Paper-ledger dashboard: return % beside R** (ZPJ: "看 R 不太直观").
   - % = R × initial stop distance ÷ entry price = the underlying's price move per trade; **no leverage, same capital per trade, summed — not an account return**. On gross R it equals the plain entry → exit move on all 471 closed trades (checked).
   - New cards: 平均收益率 **+0.13%**, 合计收益率 **+60.75%**, 最大回撤 **−17.27%** (run 48, 482 trades / 471 closed, win 35.9%, avg +0.16R, sum +74.35R, max DD −16.16R).
   - Every group table has Avg % / Sum % columns; the trade list has a % column; the equity curve has a % / R switch (default %).
- Files: `research-ui/static/app.js`, `model-review.js`, `paper-ledger.js`, `styles.css`, `index.html`; tests `test_frontend.cjs`, `test_model_review_frontend.cjs`, `test_paper_ledger.cjs`. **515 Python OK (11 skipped), all `.cjs` pass.** Static only: refresh.
- Another agent was still editing `model-review.js` / `model_review.py` (05:30 / 05:40 PST) while this was built; Claude's edits were re-checked after and are intact.

## 2026-11-09 — follow-ups (ZPJ: "continue")
- Option data note by another agent: `shotcut/conversations/2026-11-09_天勤期权数据拉取与研究台单次接入标准_01.md` (one-off fetch with `data-collection-route/tianqin/fetch_adhoc_contract.py`; catalog `series_kind: option_contract`; never added to `index_scope.json`). The 天勤期权 group keys on that same field — consistent.
- **% beside R on the 模型复盘 page too:** model trade (e.g. `−1.00R · −10.00%`), your entry / your exit rows, and the queue ledger summary (`合计 +74.35R · +60.75%`). Same formula: R × initial risk ÷ entry price.
- Dashboard group tables: 2 per row on the full page (`minmax(560px)`), so all 7 columns show without clipping.
- Files: `research-ui/static/model-review.js` (`?v=20261109_v18`), `styles.css` (`?v=20261109_v13`), `index.html`, `tests/test_model_review_frontend.cjs`. All `.cjs` pass (no Python change). Refresh to see.

## 2026-11-09 — the offline mockup's look carried into 模型复盘; offline mockup folder deleted (ZPJ)
- **ZPJ:** the offline mockup had UI worth keeping that "got lost in the real build". **Why it was lost:** the build reused the workbench's own chart / banner / side-panel styles and Claude checked functions only, never the look side by side. Rule saved: [[mockup-to-build-visual-check]].
- Carried over (all checked in screenshots):
  1. Same title style on both charts: "Macro 120m 大周期" / "Micro 30m 小周期（操作周期）" + a "Trigger 触发 K … · decide at close 收盘决策" badge; the title has its own row so the MA legend stays on one line.
  2. Faint top-left TF watermark on both charts ("30m 小周期 trigger TF", "120m 大周期 macro"); in 模型复盘 it replaces the strategy watermark (normal mode unchanged).
  3. **Review 复盘 / Paper ledger 虚拟持仓** tabs in the queue head and on the dashboard (replaced the "📈 虚拟持仓" button).
  4. Side panel: full name + "code · Long 做多 (red) / Short 做空 (green) · Live signal 实时信号" + "120m→30m 🌊 隔夜波段". The same red/green tag in queue rows and the banner.
  5. **Open in the workbench →** (prominent): leaves 模型复盘, opens the same contract at the trigger TF with live data, jumps to the trigger bar; clicking 🧭 模型复盘 again returns to that card (`state.returnTo`). `selectContract` / `selectTimeframe` now exported on `ResearchUI`.
  6. Big **File selected [S] 存入所选** (dark; grey until something is ticked) and **Next → [Space] 下一张** (blue) buttons.
  7. Light-yellow band on the bar that holds the trigger + light-grey wash over the later bars, on both charts.
- Built on top of another agent's same-day additions (⚡ machine-signal markers `modelSignalsOverlay` + "显示机器信号" toggle, "already signalled here" note when filing).
- **Deleted `e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/`** (ZPJ: "这个文件夹就可以删除了，不需要了"). Only a docstring in `research-ui/model_review_engine.py` mentioned it (updated); no code imported it.
- Files: `research-ui/static/model-review.js` (`?v=20261109_v20`), `app.js` (`v19`), `macro-chart.js` (`v5`), `styles.css` (`v15`), `index.html`, `research-ui/model_review_engine.py` (comment); tests `test_model_review_frontend.cjs`, `test_macro_chart.cjs`. **515 Python OK (11 skipped), all `.cjs` pass.** Static only: refresh.

## 2026-11-09 — three layout moves (ZPJ)
1. Chart toggles stacked in one right-aligned column: **显示已标注（Tab）** on top, **显示机器信号 ⚡** below (was side by side). Normal mode and 模型复盘.
2. **打开本地策略文件夹** moved from the left button group to the right status group, just left of 本地数据已连接.
3. **Open in the workbench →**: blue with white text, no grey subtitle. ~~Top bar right of 🧭 模型复盘, 模型复盘-only shrinking~~ → replaced (next entry).
- Files: `research-ui/static/index.html`, `model-review.js` (`?v=20261109_v21`), `styles.css` (`?v=20261109_v17`), `tests/test_model_review_frontend.cjs`. **515 Python OK (11 skipped), all `.cjs` pass.** Static only: refresh.

## 2026-11-09 — top bar never moves (ZPJ: "切换页面顶部功能区会变，不利于记住位置，容易点错")
- **Open in the workbench →** now sits in the right-hand group, **left of 打开本地策略文件夹**. Its slot is always reserved (`visibility:hidden` in normal mode, not removed), so every top-bar button keeps exactly the same position in both modes (checked side by side at 1500px).
- The space-saving now applies in both modes, so nothing shifts: the "LOCAL MARKET LAB" subtitle is hidden and the 研究 picker is 190px wide.
- **Rule:** never make the top bar's layout depend on the mode; reserve the slot instead.
- Files: `research-ui/static/index.html`, `styles.css` (`?v=20261109_v18`). All `.cjs` pass. Static only: refresh.

## 2026-11-09 — machine-signal cards that open 模型复盘 (ZPJ)
- Under each machine-signal dashed line (the "显示机器信号 ⚡" overlay another agent added), a **card in the saved-sample card style, amber** so it isn't mistaken for a sample: line 1 "⚡模型 多/空" (direction coloured), line 2 the result (`+1.15R` / `持仓中` / time). Tooltip: "点击打开模型复盘这张卡 · time · side · result".
- **Click (or Enter) opens that signal's 模型复盘 card**, from normal mode or from inside 模型复盘 (`ModelReviewUI.enter(cardId)`).
- Cards sit at the foot of the plot and stack upward to avoid your saved-sample cards (drawn after them, `appendModelSignalCards` in `app.js`); hidden when 显示机器信号 is off; the open card's own signal gets none.
- Also: the macro header stays on one line (the long "Main chart 主图 …" hint now shrinks with …) — it wrapped on cards with two macro TFs.
- Checked on 沪锡 60m 11-05 22:00 (two neighbouring signals → two cards). Files: `research-ui/static/app.js` (`?v=20261109_v20`), `styles.css` (`?v=20261109_v20`), `index.html`, `tests/test_frontend.cjs`. All `.cjs` pass. Static only: refresh.

## Open items
1. ~~The offline mockup file: sync or freeze?~~ → **deleted** (ZPJ, 11-09).
2. ~~Merge live review into Model Review~~ done. ~~Keymap for 好/差/一般~~ moot (疑问/清除). ~~0-use tools~~ retired. ~~Language~~ bilingual. ~~Pens on the macro chart~~ both charts. ~~Mockup changes 1–20~~ done.
