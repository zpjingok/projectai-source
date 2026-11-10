# 2026-11-09 — 已存样本: group by date + multi-select copy for AI

## What ZPJ asked
In the workbench right pane 「已存样本」:
1. Group the list by date.
2. Multi-select samples, then copy their paths, or paths + strategy IDs, so he can paste them straight to an AI for machine learning.
3. Follow-up: the "路径+编号" copy should start with the sentence **「都是模型没识别出来<类型>，帮我提炼条件跑全品种验证」**, with the type picked automatically per strategy.

## What was built (front end only + one whitelist line)
- New module **`research-ui/static/sample-batch.js`** (`window.SampleBatch`). Per the dev-guide rule, new features go in their own file.
  - Toolbar `#sampleBatchBar` above 样本分组:
    - **按日期分组** checkbox, remembered in localStorage.
    - **多选** / 完成多选 toggle.
    - In multi-select: 已选 N (with the strategy count when it's more than 1), 全选列表, 清空, **复制路径**, **复制路径+编号**.
  - **Grouping:**
    - By `created_at` (save time), converted to **this computer's local date**. ZPJ's Mac clock is PST, so a sample saved at 03:32 UTC on 11-10 shows under 11-09.
    - Newest day first; list order is kept inside a day; undated samples go last as 「日期未知」.
    - Sticky day headers with a count and 「选这一天」 (click again to unselect the day).
  - **Selection:**
    - A row click toggles it, and the row's 保存/编辑/删除 buttons are hidden while selecting, so there's no accidental delete or open.
    - The selection is keyed by 策略编号|样本编号 and **survives strategy switches**, so one copy can span strategies.
    - Selected rows: a blue left bar; unselected rows are faded.
  - **Path:** `<strategy folder_path>/系统记录/samples/<样本ID>.json`, the absolute path of the current-version sample JSON (folder_path comes from `/api/strategies`).
  - **Copy formats:**
    - 复制路径: one absolute path per line.
    - 复制路径+编号: the instruction line + a blank line + a header (`# 研究台已存样本 · N 个策略 · M 个样本 · 复制于 …`, plus a line explaining the columns) + per strategy `# STR-… 名称（类型）` + lines `STR-V2-0012  S-0336  rev1  /abs/path`.
  - **Type mapping (by purpose + research object, not by parsing the name):** entry+ma → 入场均线, entry+candles → 入场好K, exit+ma → 离场均线, exit+candles → 离场危险K, evolution → 行情演变.
    - Checked against the real strategies: 0010 入场好K, 0012 入场均线, 0013 离场危险K, 0014 离场均线, 0015 行情演变.
    - With several types, they are joined with 、 in the one instruction line.
  - If the clipboard is blocked, the text appears in a read-only box to copy by hand.
- `static/app.js` hooks:
  - `renderSamples` builds rows via `sampleRowHtml` and calls `SampleBatch.render(...)` when the module is loaded. Otherwise it falls back to the old list.
  - `sampleList` click: `SampleBatch.handleClick(e)` runs first.
  - `window.ResearchUI.renderSamples` is exposed.
- `static/index.html`: the `#sampleBatchBar` slot + `<script src="sample-batch.js?v=20261109_v1">` after model-review.js.
- `static/styles.css`: a `.sample-batch-*` / `.sample-day-head` / `.sample-pick` block at the end.
- `server.py`: `"/sample-batch.js"` added to the static whitelist. **This line needs a restart.** Until then the file returns 404 and the list works exactly as before.
- Docs: `research-ui/CLAUDE.md` file map, `research-ui/README.md` 「图表与工具」 bullet.
- Test: `research-ui/tests/test_sample_batch.cjs` covers wiring, day grouping, select-row/select-day, cross-strategy selection, both copy formats, the instruction line, and the type mapping.

## Verified
- A real-Chrome run on an isolated preview server (port 18781, a copy of STR-V2-0012 without datasets; deleted afterwards), driven via DevTools:
  - The toolbar rendered over 314 rows.
  - The grouped headers were right (2026-11-09 16 个, 11-08 12, 11-06 10, 11-05 12).
  - 选这一天 + a row toggle → 已选 15, row actions hidden.
  - **Both copy buttons put the expected text on the real clipboard**, and the copied path exists on disk.
  - The grouping preference survives a reload.
  - Screenshot: `research-ui/runtime/artifacts/sample-batch-4.png`.
- Tests: Python discover OK (11 skipped), JS 18/18 OK.
- The instruction-line follow-up was tested by unit test + the real-strategy mapping check, not re-screenshotted.

## Round 2 (ZPJ, same day): simpler defaults
- ZPJ asked:
  1. Grouping on by default.
  2. Selecting always available, without pressing 多选; while samples are selected, clicking a sample must still open its chart (the existing behaviour).
- Changes in `static/sample-batch.js`:
  - `groupByDate` defaults to true; only a stored `'0'` (the user unticked it) turns it off.
  - **~~多选 / 完成多选 button and "selecting" mode~~ removed.**
    - Every row now has a checkbox cell `.sample-pick-box[data-pick]` beside the unchanged app.js row.
    - **Click the checkbox = select**; click anywhere else on the row = app.js opens the sample as before.
    - The row buttons stay visible; 选这一天 is always shown.
  - Toolbar is always: 按日期分组 · 已选 N · 全选列表 · 清空 · 复制路径 · 复制路径+编号.
  - CSS: removed the faded-unselected and hidden-row-buttons rules; selected rows keep the blue left bar.
- Verified in real Chrome with real mouse clicks:
  - Preview copy: defaults right (21 day headers, 315 checkboxes, row buttons visible); two checkbox clicks → 已选 2.
  - **On ZPJ's live 8780** (read-only, throwaway profile): ticked S-0132 + S-0133, then clicked the S-0134 row body → toast 「正在编辑 样本 S-0134」 and the chart switched to its market (纯碱指数 2日); the two selections were kept.
  - Screenshot: `research-ui/runtime/artifacts/sample-batch-6.png`.
- The live server already served the module at this point (ZPJ had restarted). This round is static files only → refresh the browser.
- Tests: Python discover OK, JS all OK. README + CLAUDE.md updated.

## Round 3 (ZPJ, same day): toolbar trimmed
- ZPJ: don't show 「按日期分组」, 「已选 N」, 「全选列表」 on the page.
- **Removed all three.**
  - Grouping is now **always on**: no toggle, and the old localStorage key `research-sample-group-by-date` is no longer read.
  - The toolbar is only **清空 · 复制路径 · 复制路径+编号**. The selected count now shows only in 清空's hover tooltip and in the copy toast.
  - Dropped the dead handlers and the `.sample-batch-group` / `.sample-batch-count` CSS.
- Verified:
  - DOM dump of the live 8780 page: toolbar buttons = ['清空', '复制路径', '复制路径+编号'], 17 day headers, 127 checkboxes.
  - `test_sample_batch.cjs` now asserts the 3 labels are gone.
  - All JS + Python tests OK. Static files only → refresh the browser.

## Round 4 (ZPJ, same day): button alignment + removed 样本分组 row
- ZPJ:
  - the three buttons weren't aligned or consistent (清空 was quiet-btn, the copy buttons secondary-btn, and they wrapped);
  - the toolbar wasted vertical space;
  - the 「样本分组 / 全部分组 / 事件 0 个唯一编号…」 row is useless on the page.
- **Buttons:**
  - All three now use one class, `.sample-batch-btn`: 24 px tall, 1 px border, 5 px radius, 9pt, no wrapping, a blue hover, a faint disabled state.
  - The bar padding went from `4px 0` to `0 0 6px`.
  - Measured on live 8780: all 3 buttons at top 104 / h 24. The list's first day header starts 46 px below the tabs; it was ~48 px plus a second button row and the filter row.
- **~~样本分组 row~~ removed** from `index.html`, along with `#sampleGroupFilter` and `#sampleGroupCount`.
  - `app.js`: `$('sampleGroupFilter')?.addEventListener(...)` is now null-safe. Without this the page would have crashed at startup.
  - `filteredSamples()` / `renderSampleFilters()` already handled a missing element → the list shows all samples.
  - Sample `research_meta.groups` / `event_id` data are untouched.
- Tests:
  - `test_research_frontend.cjs` no longer requires `sampleGroupFilter` and asserts the row is gone.
  - `test_sample_batch.cjs` no longer expects the filter row next to the toolbar.
  - All JS + Python OK.
- Screenshot: `research-ui/runtime/artifacts/saved-pane-2.png`.
- Static files only → refresh the browser.

## Round 5 (ZPJ, same day): IDs instead of paths in the AI prompt
- ZPJ: in the copied prompt, replace the full path (`…/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples/S-0321.json`) with the format **`STR-V2-0012/ S-0321`**.
- **Current 「复制路径+编号」 output:**
  ```
  都是模型没识别出来入场均线，帮我提炼条件跑全品种验证

  STR-V2-0012/ S-0321
  STR-V2-0012/ S-0322
  ```
  - The type in the instruction line is still automatic per strategy (several types joined with 、).
  - ~~The `#` header lines (count / copy time / column legend / per-strategy name), `revN`, and full paths~~ are **removed** from this format.
  - An AI working in the repo resolves an ID via `strategy-research-v2/STR-V2-*/系统记录/samples/<样本编号>.json`.
- 「复制路径」 is unchanged (full absolute paths, one per line).
- The button label is still 「复制路径+编号」, although it now copies IDs only. Rename if ZPJ wants.
- Tests: `test_sample_batch.cjs` asserts the exact new output; all JS OK. README updated. Static file only → refresh the browser.

## Round 6 (ZPJ, same day): newest-updated on top
- ZPJ: inside the date groups, list the most recently updated samples first, so they're easy to find.
- `static/sample-batch.js`:
  - Grouping **and** in-group order now use the **last save time**: `savedAt = updated_at || created_at`. Before, grouping used `created_at` and kept list order.
  - Newest day first; inside a day, newest save first; undated last.
  - 「选这一天」 uses the same key.
  - Effect: editing an old sample moves it to the top of today's group (Claude's choice; it matches "最新更新的放上面").
- Checked on real STR-V2-0012 data, today's group:
  - S-0338 (05:06Z) → S-0337 → **S-0331 (edited 04:03Z, moved above S-0336)** → S-0336 → …
- Test: `test_sample_batch.cjs` asserts the in-day newest-first order, plus an old sample edited today topping today's group. All JS OK. README updated. Static file only → refresh.

## Closed (ZPJ 2026-11-09: "ok")
- Feature accepted.
- **Button label stays 「复制路径+编号」** even though it now copies IDs only. ZPJ: 不用管. Don't raise it again.

## Round 7 (ZPJ, same day): checkbox not vertically centred → fixed
- `static/styles.css`: `.sample-pick-box` changed from `align-items: flex-start; padding: 7px 3px 0 4px` to `align-items: center; padding: 0 3px 0 4px`. The checkbox now sits at the vertical middle of each two-line row.
- Verified on a live-page screenshot: `research-ui/runtime/artifacts/saved-pane-3.png`. JS tests OK. CSS only → refresh.

## Next step
None pending. Possible follow-ups only if ZPJ asks: add contract/timeframe per line, or change the instruction wording.
