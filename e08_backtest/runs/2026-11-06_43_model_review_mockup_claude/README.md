# Run 43 — Model Review page mockup v4 (not a backtest)

2026-11-08. This is a visual draft of the planned **Model Review** page (模型复盘) for ZPJ to look at before anything is built in the workbench.
- v4 **merges the live signal review (实时信号复盘) into Model Review** (ZPJ 2026-11-07: merge yes, don't build yet).
- It replaces v3 in the same folder (ZPJ: no new folder).

## Open it
- Double-click `model_review_mockup.html` (about 3.4 MB). It's offline (system fonts, English + smaller Chinese; ZPJ: bilingual). Its data is a **snapshot taken when `make_mockup.py` ran** (rebuilt 2026-11-08 evening on run 48).
- **Status (2026-11-08):** design reference only. The real page is the workbench's 🧭 模型复盘, which reads live data. The mockup is not kept in sync.
- **Jump to the real thing:** every live card has "Open this card in the workbench →" (`http://127.0.0.1:8780/#model-review/<card id>`), the header has "Open the workbench Model Review →", and each paper-ledger row has "Workbench 工作台 →". The workbench must be running on 8780. A card that's no longer in the monitor's list (e.g. after an engine change) shows a message instead.
- Walkthrough states for screenshots: add `#judged` (a judged card with marks), `#ledger` or `#batch` to the file URL.
- Nothing is saved. Labels, pens and filing live in page memory only.

## Sources (header switch)
| Source | What the cards are | Trade result on the card |
|---|---|---|
| **Live signals 实时信号** | The V1 live monitor's own signals (`live_monitor/state/signals_index.json`), merged into **events**: same symbol + micro bar + side. Several TF pairs firing together become one row, with each pair's macro chart switchable. Charts are embedded for the **last 3 days** (48 events); the ledger tab uses every trade. | **The paper ledger's own numbers** (`positions.json`): entry / stop / exit / R. Open positions show "open, floating R". |
| **History 历史候选** | Raw run 43 engine signals (`generate_clean_signals`, S4B_pure_sync + F2_anti_chop) from before the ledger starts: 4 pairs, 2 random per pair (seed 43). No position filter. | run 43 `simulate_single_exit_trajectory`, X1_mfe_decel, hold 48. |
| **Sample batches 样本批次** | 3 of ZPJ's STR-V2-0012 samples (single timeframe). The chart is cut at his 回调结束点; "your pens when you drew it" can be toggled on. | run 43 exits from the 回调结束点 bar. |

**Checks printed by `make_mockup.py` (2026-11-08 build):**
- 44/44 closed live trades in the cards match a run 43 re-simulation within 0.02R; 4 are still open.
- 48/48 live and 8/8 history trigger bars pass all 9 gate rows. So the strips reproduce the engine's own entry logic.
- The model version select = the live config: `2026-11-06_43_横盘过滤与MFE离场解剖_antigravity` · S4B_pure_sync + F2_anti_chop + X1_mfe_decel + Safe_Pyramiding.
- The next evolved version will get its own ledger and stats (shown as a disabled option).

## What changed from v3 (ZPJ decisions 2026-11-07)
1. **R from the engine, not JS.**
   - ~~v3 re-implemented run 42's exits in JS~~ → **replaced.** Live cards use the ledger.
   - A re-marked entry (R) is looked up from a table `make_mockup.py` precomputes with run 43's `simulate_single_exit_trajectory` for every bar.
   - Your exit (exit K box) = the close of the box's last bar, in R of the entry you used, shown next to the model's exit R.
2. **Entry K box pen (4)** added, so filing to **STR-V2-0010** works (all 117 of its samples are entry_candles boxes).
3. **0014 filing:**
   - Needs post-entry evolution pens (5) + **演变状态 良性 / 劣性 / 暂不确定** (all 21 samples have it).
   - 入场背景 is optional: a checkbox can carry the **model highlights** as background. The model highlights are machine marks (MA3/5 as S-line evidence, MA20/35/60 as trend background, from `run_strategy_adapter.py`), not ZPJ's 入场背景笔.
   - 持仓判断点 is optional in 0014, so it isn't asked.
4. **Exit K box (6)** = drag across one or more bars, like 0013's 40 samples.
5. **Source switch** live / history / batches; **model version** select with separate ledgers per version.
6. **Queue:**
   - One row per event, Long / Short split (segment toggle with counts).
   - Filters: status (未判 / 已判 / 已存 / 全部), symbol, TF pair. Newest first, grouped by date.
   - **No result in the queue until you judge.**
7. **Open positions:** judge the entry now; the result card shows "open"; it comes back when the ledger closes it.
8. **Paper ledger tab 虚拟持仓:**
   - All 208 ledger trades: count / open / closed / win% / avg R / sum R.
   - Tables by direction, TF pair, micro TF, symbol, exit reason; an equity curve in R by exit time.
   - Filters; "Open card" jumps to the card when it's embedded.
9. **New signals every 5 min:** a "Simulate a new signal" button shows the badge and queue updating without touching the current card or drawing.
10. **One trigger TF only (single-TF cards):**
    - The top chart becomes a **reference macro** (×4–6, e.g. 15m → 60m / 120m), with a yellow "Reference only — not a trigger condition" badge.
    - TF chips switch it; it can be collapsed (the micro chart then gets taller).
    - Multi-pair events use the same chips, marked "✓ trigger".
11. **Gate strips = run 43's entry layers on every bar up to the trigger** (blue pass / grey fail / blank n/a):
    - Macro trend, macro slope/curvature, MA20/35/60 order, anti-chop, bounded pullback zone, sweet spot, MA3/5/10 converged, multi-MA sync turn, trigger bar, + "All".
    - The side table shows raw values at the trigger, with each rule on hover.
    - Gates use the first (smallest) macro TF of the event.
    - Not drawn: the 6-bar cooldown and "first trigger per macro bar" (bookkeeping).
12. **Reasons for Good and Bad.** Each chip shows the layer it most likely points at (e.g. 均线缠绕 → 防横盘). You can add your own (page memory only).
13. **Your exit R vs the model's exit R** (exit is the weakest area).
14. **Right column:** Q/W/E pinned at the top, results + filing pinned at the bottom, keys in the "?" popover.
15. **Drag to pan** (wheel = zoom), **crosshair synced** across macro and micro, **pens on both charts** (ZPJ: macro too).
    - "Before" pens stop at the entry bar on micro, and at the last closed macro bar on macro.
16. **MAs = the workbench's 11** (MA3 … MA600), same colors.
    - The price scale follows the bars; MAs widen it by at most 12%, so MA300/600 don't squash candles.
17. **Negatives:** Bad with no better entry stays in Model Review and is noted as stored in `model_review/negatives` (lookalike-false), readable by backtests. The location is a proposal.
18. Filed samples would carry `source: model_review` + signal id(s) + model version.

## Still open (ZPJ decides later)
- **Keymap:** provisional (Q/W/E, 1–6, R …). It clashes with the workbench's W/E = 多/空. ZPJ: decide after the features are settled.
- **Build approach (ZPJ 2026-11-08):** keep Model Review's functions consistent with the outer workbench, or move those workbench functions into this page, so a change in one place carries over.
  - Implication for the build: reuse the workbench chart + pen code (`static/app.js` MAS / brush / samples) instead of this mockup's SVG.
- The 0-use visible tools in the workbench (0014 extras, 0015 legacy stages, live-mode stop tools): retire or fold.

## Rebuild / check
`cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B e08_backtest/runs/2026-11-06_43_model_review_mockup_claude/make_mockup.py`
- Files: `make_mockup.py` (data, gates, ledger cross-check, re-mark table) + `template.html` (page) → `model_review_mockup.html`.
- The run 43 engine is loaded read-only via `live_monitor/run_strategy_adapter.py` (the same path the live monitor uses). Nothing in `e08_backtest/*.py` or the antigravity folder is changed.
- The live cards change as the monitor keeps running; the script always takes the latest 3 days.
