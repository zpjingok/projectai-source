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

## Decisions ZPJ still needs to make
1. ~~Merge live review into Model Review?~~ → **Yes (ZPJ). Build later.**
- Look at mockup v4 and list changes. Still open after that: the keymap, retire/fold the 0-use tools, and the build approach (reuse workbench components).
2. Keymap for 好 / 差 / 一般 on the Model Review page (the W/E conflict).
3. The 0-use visible tools (0014 / 0015 / live mode): retire or fold.
4. Page language: Chinese main or bilingual.
5. Allow pens on the macro chart too, or micro only?
6. Which mockup changes (1–20) to accept → then Claude updates the mockup (a new run folder) before any workbench build.
