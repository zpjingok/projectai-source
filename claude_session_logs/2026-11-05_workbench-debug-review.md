# 2026-11-05 — Workbench (research-ui) debug & review

## What was checked
- Full test suite, run from the right folders:
  - JS: 14/14 `research-ui/tests/*.cjs` pass. **Run them from the project root** (`node research-ui/tests/x.cjs`); from inside `research-ui/` they fail with ENOENT, which is a cwd issue, not a bug.
  - Python: 479/495 pass. The other 16 (in 10 modules) open localhost sockets, and Claude's shell blocks those (even `curl 127.0.0.1:8780` fails). That's an environment limit, so those 16 are **unverified here, not failing**. Run them on your own terminal to confirm.
- Every DOM id used in `app.js` / `live-monitor.js` (305) exists in `index.html` or is created in JS. `node --check` passes on every static JS file.
- All 12 live-signal datasets saved in STR-V2-0012 (`系统记录/datasets/live_snapshot_*`) match their own digests, so **no saved sample was corrupted**.

## Fixed (code changed)
1. **Live snapshot save could silently swap in different bars** (`research-ui/live_monitor_bridge.py` `resolve_live_snapshot_dataset`).
   - Old behavior: if the V1 snapshot file was missing (V1 replay with `reset_state` deletes all snapshots), it rebuilt bars from today's local data. The window was 240 bars before the signal and 80 after, falling back to the last bars if the signal time wasn't found. That got saved under the original frozen id, and the digest was never checked. Even a made-up id (`…:deadbeef`) was accepted.
   - New behavior: the snapshot must exist, its sha256[:16] digest must match the id, and contract and timeframe must match. Otherwise the server returns 409 `dataset_version_unavailable` (same rule as every other save path: never substitute data for a frozen id).
   - What you'll see: if V1 wiped its snapshots while a signal was open, saving fails with the "行情版本已不可用" message. Re-open the signal and save again.
2. **Live save fallback to `strategies[0]`** (same file, `save_reviewed_sample`). It could pick an exit or evolution strategy. Downstream already rejected that ("sample purpose does not match"), so no data damage. Now it fails with a clear "no entry MA strategy" message instead.
3. **The server hid all errors** (`server.py`). `log_message` is silenced and the catch-alls returned 400/500 with no traceback. Added `_log_unexpected()`: real crashes (not normal ValueError/KeyError rejections) now print a traceback in the server's Terminal window.
4. Tests:
   - `tests/test_live_monitor_bridge.py` was rewritten to run on a temp copy. The old version wrote into the real `live_monitor/state/signals_index.json` while the V1 daemon is live, which could clobber its writes. It also has new tests for fixes 1 and 2.
   - `tests/test_evolution_review_prompt.py` now imports correctly via `python -m unittest tests.…` too.

## ⚠️ Needs action
- **Restart the workbench** (server on 8780 still runs old code). Save open drafts first.

## Decided: V1 live outcome default stays 成功 (ZPJ 2026-11-06)
- Facts: the form default `success` is ZPJ's rule (需求.md line 540). V2 live saves force `pending`; V1 saves use the form value. 15/16 live samples in STR-V2-0012 (S-0217…S-0293) are `success`.
- **ZPJ: do not change.** Keep this in mind when counting evidence from live-saved samples.

## Done in round 2 (ZPJ approved, 2026-11-05)
- **Live signal list polling** (`research-ui/static/live-monitor.js`, bottom). Was every 30 s even with the panel closed. Now:
  - 1 load at page start, so the badge count shows.
  - After that, a refresh every **5 min, only while the panel is open**.
  - Opening the panel still refreshes immediately, and the ↻ 刷新清单 button still works.
- **`research-ui/README.md` 启动 section.** macOS is now first: double-click `启动研究台.command` or run `./start-research-ui-mac.sh`; env vars; how to restart. Windows is kept below as reference.
## Round 3 (2026-11-06)
- **Correction:** the README's "每60秒" was NOT wrong. app.js has two timers:
  - `refreshCatalog`, every 60 s: checks the catalog for new data.
  - `checkAndRefreshLiveBars`, every 3 s: the chart's 「实时跳动」 toggle. It's on by default, Tianqin contracts only. It pauses when the tab is hidden, while viewing or editing a saved sample, during review/scan, with a live signal loaded, while dragging, or while saving.
  - README now documents both, plus the 5-min live-panel refresh (行情与时间 section).
- **app.js split decision recorded** in `research-ui/README.md` → new section 「代码维护约定」:
  - Don't split it all at once. Split one piece at a time, only when that area has a hard bug or needs a big feature.
  - Each piece follows the `live-monitor.js` pattern: its own file, added to `index.html` and to the `server.py` static whitelist, then run all `tests/*.cjs` from the project root and click-test in the UI.
  - Also noted there: server error tracebacks show in the Terminal window.
  - Why README and not AGENTS.md: AGENTS.md only covers prompt and release rules and gets copied into the release.

## Improvement ideas (still open)
- `STR-V2-0012` is hard-coded in several places (bridge, live-monitor.js, config).

## Round 4 (2026-11-06): the 16 socket tests verified ✅
- Claude's sandbox only allows local port 8780. Python can bind a random port but cannot connect to it, so the HTTP tests can't run inside Claude.
- ZPJ ran the 10 HTTP modules in his own Terminal. **All OK**: aesthetic_k_workers, bars_etag_http, chart_snapshot, continuous_backend, continuous_migration, post_entry_evolution, rule_matching, save_dataset_cache, snapshot_resolver, strategy_folder_delete. The one skip in strategy_folder_delete is a built-in skip, not a failure.
- **Whole suite now passes**, Python and JS, including this review's fixes.
- Tip: the `!` prefix only works in Claude Code's input box. In Mac Terminal, `! cmd && …` flips cd's success into failure, so everything after `&&` is skipped. Paste without `!` there.
- How to rerun these tests yourself (in Terminal, no `!`):
  `cd ~/Downloads/ProjectAI/S_Research/research-ui && for n in <modules>; do NO_PROXY=127.0.0.1,localhost ../.venv/bin/python -X utf8 -m unittest -q tests.$n 2>&1 | tail -1 | sed "s/^/$n: /"; done`

## Round 5 (2026-11-06): HTTP tests now run inside Claude ✅
- Local test permissions were updated (by ZPJ / another session). There's a new runner, `research-ui/scripts/run_sandbox_http_tests.py`, which puts temp files under `runtime/tests/sandbox-http/`, plus a new test `tests/test_sandbox_http.py`.
- Command (from the project root):
  `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B research-ui/scripts/run_sandbox_http_tests.py`
- Result: **104 run → 103 pass, 0 fail, 1 skip.** The skip is the Windows-junction test, which can't run on a Mac.
- Someone else also edited `server.py` at 04:23: static files are now sent with no-cache headers, so the browser won't keep a stale app.js. Claude's fixes (`_log_unexpected`, strict live snapshot) are still in place.

## Blockers for further workbench changes (as of 2026-11-06)
1. **No git checkpoint.** research-ui has 46 uncommitted changes (16 new files); the last commit was 2026-10-28. **ZPJ 2026-11-06: he does git himself. Claude does not commit.**
2. **UI can't be seen by Claude.** JS tests are node mocks, and Chrome is off for now. UI changes need ZPJ to click-check (or allow Chrome later).
3. **Restart is ZPJ's job.** Claude won't restart 8780 because of possible unsaved drafts, so every change needs ZPJ to restart.
4. **Several editors.** Files changed under us during this session. Agree on one agent editing the workbench at a time.
5. Release sync (`scripts/sync_release.ps1`) needs PowerShell, which isn't on this Mac. This only matters if the portable release must be updated.
6. app.js: long lines make edits slower. Per the README decision, split one piece at a time only when needed.

## Round 6 (2026-11-07): Claude can now see the workbench page
- Tool: `/usr/bin/python3 -B /Users/zpjing/Downloads/ProjectAI/CodexClaude/outputs/controlled-workbench-browser.py capture`.
  - It's a headless Chromium in a VM that only reaches 127.0.0.1:8780.
  - It returns the page text and saves a screenshot to `CodexClaude/runtime/controlled-browser/artifacts/workbench.png`.
  - Read-only: it loads the homepage and can't click.
- **Reading the screenshot was blocked** (outside the working directories). For the screenshot, ZPJ must allow that read, or the PNG must be saved inside S_Research.
- What the page shows:
  - The page loads.
  - 5 strategies; 0014 is now named 「入场后 MA 演变」.
  - 22 contracts.
  - The MA list now includes MA300 and MA600.
  - The nav still has 每日审美复核 and 📡 实时信号复盘 (208).
- **Red toast in both captures: `持续研究状态读取失败：Failed to fetch`.**
  - Source: `loadResearchState()` → `GET /api/strategies/STR-V2-0010/research`, then `/rules`.
  - Called directly with curl, both return 200 in under 0.05 s. So it's most likely the VM's connection relay (many requests at page load), not the workbench.
  - **Resolved (ZPJ 2026-11-07): the toast does NOT appear in his own browser.** It's a VM browser relay artifact, not a workbench bug. Ignore it in future captures.

## Round 7 (2026-11-07): access check — read + write OK
- New rules: CLAUDE.md has "Workbench UI Development & Access", and there's a new `research-ui/CLAUDE.md`.
  - Read the page via curl. Never use QEMU VM browsers.
  - Keep `/aesthetic.html` + `/aesthetic.js` + the `api/aesthetic` routes. This fits the Model Review plan: hide the nav entry only.
- **Read:** all OK via curl.
  - `/`, `/app.js`, `/styles.css`, `/live-monitor.js`, `/aesthetic.html`: 200.
  - `/api/catalog`, `/api/strategies`, `/api/strategies/STR-V2-0012/research`, `/api/bars?...10m` (4.6 MB): all 200, ≤0.3 s.
- **Write:** research-ui files are writable; creating and deleting a file in `research-ui/` works.
- **Tests (2026-11-07):**
  - `../.venv/bin/python -m unittest discover tests`: 501 run, 2 fail, 11 skipped. Both failures are in `test_sandbox_http` (port fallback). The same tests **pass via `research-ui/scripts/run_sandbox_http_tests.py`** (104 OK, 1 skip), so this is a test-order/environment interaction under plain discover, not a workbench bug.
  - JS: 3 of 14 fail because they are **outdated tests**:
    - `test_ma_underlay.cjs` and `test_research_frontend.cjs` expect `<script src="app.js">`, but `index.html` now has `?v=20261106_v6` cache-busting tags.
    - `test_research_upgrade_capture_behavior.cjs` expects 9 MAs, but MA300/MA600 were added.
    - These changes were made by someone else (`index.html` last committed in e14cd58 on 2026-11-06).
  - Doc problem: `research-ui/CLAUDE.md` says `python3 -m unittest …`. On this Mac `/usr/bin/python3` is 3.9 without pandas, so the right interpreter is `../.venv/bin/python`.
- ~~Pending ZPJ: update the 3 outdated JS tests and the CLAUDE.md test command?~~ Done in round 8.

## Round 8 (2026-11-07): MA300/MA600 highlight bug fixed + all test failures fixed
- **Bug (ZPJ):** after he added MA300/MA600 to the chart (commit d46a9df, `app.js` `MAS` only), the highlight pen couldn't be used on them.
  - Reproduced in the pen harness: the pen grabbed MA20 but returned `null` on MA300/MA600, and the server's `validate_ma_segments` rejected periods 300/600 (`invalid ma_segments[0].period`).
  - Second hidden bug from the same cause: the strategy settings dialog builds its 重点关注均线 checkboxes from `MAS`, so it offered 300/600, but the server would reject the save.
  - Third: the exit-review S-anchor dropdown offered `MA558`, which the server never accepted.
- **Fix:**
  - `static/app.js` `MA_SEGMENT_PERIODS` += 300, 600
  - `schema.py` `FOCUS_MA_PERIODS` += 300, 600
  - `static/index.html` S-anchor option 558 → 600
  - `data_adapter.MA_PERIODS` not changed: the front end computes 300/600 from closes, and the server recomputes highlights from closes with `compute_research_sma`.
  - Checked on real palm-oil 10m data: server strokes on MA300 / MA600 get real values (9392.8 / 9589.4).
  - Side effect: in `exit_measurements`, when the S anchor = MA168 with no warning pens, "next MA" is now MA300 instead of the old MA35 fallback.
- **Tests:**
  - `test_ma_brush.cjs`: the old "300 = unsupported" assertion now uses period 7; added MA300/600 positive checks.
  - `test_ma_annotations.py`: new test that MA300/600 are accepted.
  - 3 outdated JS tests now accept `?v=` script versions and the 11 MAs.
  - `test_sandbox_http.py`: the blocker sockets now set `SO_REUSEADDR`. Cause: TIME_WAIT left by earlier HTTP tests made the blocker silently fail to bind, so the server still got 18780.
  - **Now: full discover 502 OK (11 skipped), HTTP runner OK, JS 14/14 OK.**
- **⚠️ Restart needed for the server half:** the `schema.py` change only loads after ZPJ restarts 8780. The front-end files are already served (curl shows the new `MA_SEGMENT_PERIODS` and the MA600 option). Until the restart, saving a sample with an MA300/600 stroke is still rejected.

## Next concrete step
Restart the workbench (save drafts first) so the bridge, server and polling fixes load. Nothing else is pending from this review.
