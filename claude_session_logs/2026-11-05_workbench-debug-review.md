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

## Next concrete step
Restart the workbench (save drafts first) so the bridge, server and polling fixes load. Nothing else is pending from this review.
