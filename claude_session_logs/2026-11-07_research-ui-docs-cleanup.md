# 2026-11-07 — research-ui rule/doc files cleanup (plan, waiting for ZPJ's OK)

ZPJ: the rule files in `research-ui/` feel very redundant after many rounds; tidy them. Claude mapped every .md file first. **Nothing has been moved or edited yet.**

## Inventory (13 .md files) and who depends on them
| File | Lines / date | Depended on by | Verdict |
|---|---|---|---|
| `RULE_FORMAT.md` | 82 / 10-12 | `matching_store.py:158` (points AI to the doc), `scripts/sync_release.ps1`, `tests/test_release_sync.py` | **Keep** (code + release locked) |
| `PROCESS_RULE_FORMAT.md` | 13 | same | **Keep** |
| `EVOLUTION_RULE_FORMAT.md` | 55 | same | **Keep** |
| `DYNAMIC_MA_FORMAT.md` | 9 | release script + test | **Keep** |
| `prompts/research_review.md` | 171 / 11-04 | `store.py`, several tests; AGENTS.md says it's the single prompt source | **Keep** |
| `prompts/evolution_research_review.md` | 5 | release + tests (old-link stub) | **Keep** |
| `prompts/continuous_research.md` | 0 (empty) | AGENTS.md: never delete the source compatibility file | **Keep** |
| `AGENTS.md` | 19 | release script copies it to the release-root `AGENTS.md`; tests check that | **Keep, untouched** (prompt + release rules only) |
| `CLAUDE.md` | 49 / 11-07 (new, untracked) | — | **Make it the single dev guide for agents** |
| `README.md` | 96 / 11-06 | — | **Human-facing only** |
| `规则匹配使用说明.md` | 43 | README link, release + test | **Keep, small fixes** |
| `IMPLEMENTATION_PLAN.md` | 70 / 2026-09-16 | only the file list `SOURCE-FILE-MANIFEST.txt` | **Archive** — the original Sept plan: Wind data, 7 MAs, the batch API (now 410 retired), the old `strategy-research` |
| `数据登记与MT4合并说明.md` | 48 / 2026-09-17 | 需求.md + the file list | **Archive** — Wind is retired, MT4 isn't on this Mac, and `register_dataset.py` / `registered-datasets.json` no longer exist |

## The real overlaps / errors found
- **3 places give agent dev rules:** root `CLAUDE.md` (the "Workbench UI Development & Access" section), `research-ui/CLAUDE.md`, and README's 「代码维护约定」 section (added by Claude 2026-11-06).
- README 目录 and `research-ui/CLAUDE.md` §2 both list the file map.
- `research-ui/CLAUDE.md` gives the test command `python3 -m unittest …`. On this Mac `/usr/bin/python3` is 3.9 without pandas, so it must be `../.venv/bin/python`. The HTTP runner `scripts/run_sandbox_http_tests.py` isn't mentioned.
- README 目录 lists `reference/`, which doesn't exist.
- `规则匹配使用说明.md`:
  - It ends with a Windows-only `<style>` block (Microsoft YaHei font).
  - It links to `../行情标注研究界面_验收.md`, which doesn't exist.
- The three rule-format docs repeat the same "Quality flag interpretation" paragraph. Left as is: they're machine-facing and code points to each one separately.
- `SOURCE-FILE-MANIFEST.txt` is only a file list (not checked by code). When the 2 files are archived, update their 2 lines there.

## Proposed plan (Claude, needs ZPJ's OK)
1. Move `IMPLEMENTATION_PLAN.md` + `数据登记与MT4合并说明.md` → `handoff/archive/20261107-research-ui-old-docs/`, with a 3-line README saying why. Update their lines in `SOURCE-FILE-MANIFEST.txt`.
2. `research-ui/CLAUDE.md` becomes the one agent guide:
   - Fix the test command (`.venv` + HTTP runner).
   - Move README's 「代码维护约定」 into it.
   - Add one line: "prompt / release rules → AGENTS.md".
   - Keep the file map here, short.
3. `README.md` becomes human-only: drop 「代码维护约定」 (moved) and the missing `reference/` line.
4. `规则匹配使用说明.md`: delete the Windows `<style>` block and the dead link line.
5. Root `CLAUDE.md` "Workbench UI Development & Access" section → shrink to a 2-line pointer to `research-ui/CLAUDE.md`. It's the root rules file, so **only with ZPJ's OK**.
- Result: 13 → 11 .md in research-ui. One agent guide (CLAUDE.md), one prompt/release rule file (AGENTS.md), one human README; the format specs stay as they are.

## DONE (ZPJ: 「全部做」, 2026-11-07)
1. Archived `IMPLEMENTATION_PLAN.md` + `数据登记与MT4合并说明.md` → `handoff/archive/20261107-research-ui-old-docs/`, with a README saying why.
   - Updated their 2 lines in `SOURCE-FILE-MANIFEST.txt`.
   - Updated the one live link in the root `行情标注研究界面_需求.md` (line ~1101). Old handoff archives still mention the old path; left as history.
2. `research-ui/CLAUDE.md` rewritten as **the single agent dev guide**:
   - a file-role map
   - Mac start + "restart is ZPJ's job"
   - curl / capture reading (VM toast = ignore)
   - aesthetic protection
   - **the 3 places to change when adding a chart MA**
   - the app.js split rule (moved from README)
   - "ZPJ does git"
   - **correct test commands**: `.venv`, the HTTP runner, JS tests from the project root
3. `README.md` (human-facing):
   - MA lines now list 3…168/300/600 with the MA300 `#DD0916` / MA600 `#F0949A` colours.
   - Removed the 「代码维护约定」 section (moved) and the missing `reference/` line.
   - Added a pointer to CLAUDE.md / AGENTS.md.
4. `规则匹配使用说明.md`:
   - Removed the Windows `<style>` font block.
   - Replaced the two dead acceptance pointers with "tests in `tests/test_rule_matching.py`".
5. Root `CLAUDE.md` "Workbench UI Development & Access" shrunk to 2 lines pointing to `research-ui/CLAUDE.md`.
- Untouched on purpose: AGENTS.md, the 4 format docs, `prompts/*`.
- Result: **13 → 11 .md** in research-ui.
- Verified (before round 2 below):
  - `test_release_sync` + `test_evolution_review_prompt` OK
  - full discover 502 OK
  - HTTP runner OK
  - 14/14 JS OK

## Round 2 (2026-11-07): 重点关注均线 removed + content audit
- **ZPJ: delete the 重点关注均线 setting.** Samples no longer use it; everything is left to AI research.
  - Done, UI only:
    - Removed the `focusMaField` fieldset from the strategy dialog in `static/index.html`, and updated the dialog hint text.
    - Removed `renderFocusMaOptions` + its calls from `static/app.js`; the dialog submit now sends only `name`.
    - Removed the `.focus-ma-*` CSS.
    - `test_frontend.cjs` now asserts the field is gone.
  - Back end untouched: `focus_ma_periods` stays stored and copied into the sample `strategy_context`. All 5 strategies already have `[]`, so nothing changes and no data was touched.
  - Live already (static files); no restart needed for this part. Tests: JS 14/14, Python discover OK.
- **MA35 → MA300 explained to ZPJ** (exit measurements: "next MA up" after the S-line MA; MA168 used to fall back to MA35 because it was last in the list).
- **Content audit (proposal, not done yet):**
  - README:
    - "not a live subscriber" is outdated.
    - Old Windows start block.
    - L31: the old `strategy-research/` archive is described but MISSING on this Mac. "关闭终端会停止服务" appears twice.
    - L36 / L46: 重点均线 text, now removed.
    - L52–54 / L58: MT4 wording, but the catalog = 22 Tianqin only.
    - The MA list is written twice (L44 + L56).
    - L72 / L75: `reviews/` "Sol 验收"; only `simplify-20260930` remains.
    - The "JSON is the sole source / MD only summaries" rule appears twice (L31 + L83).
    - The 规则匹配 section duplicates 规则匹配使用说明.md.
  - 规则匹配使用说明.md:
    - Step 1 says "右侧…规则匹配"; the UI is now the top 「匹配复核」 toggle.
    - Step 5 has a long 重点/辅助 paragraph, now always "规则依赖".
    - "Codex" should be "AI".
    - The handoff section partly overlaps `prompts/research_review.md` (白名单/新版本/镜像/去重 appear in both; 后见之明 and 未解释样本 only here).
  - The 3 rule-format docs each carry the same "Quality flag interpretation" paragraph → keep one in RULE_FORMAT and link it from the other two.
  - Out of scope on purpose: `prompts/research_review.md` (single prompt source; editing it changes every study's generated prompt, and AGENTS.md has strict rules) and AGENTS.md.

## Round 2 content cleanup DONE (ZPJ "ok go", 2026-11-07)
- **README.md rewritten (96 → 69 lines)**, keeping every still-true statement.
  - Fixed:
    - The intro now says it reads registered Tianqin data incl. the local live cache, and doesn't subscribe or trade.
    - Dropped the missing old `strategy-research/` archive.
    - MT4 wording → Tianqin only (22 contracts).
    - Removed the 重点均线 text.
    - `reviews/` now says only `simplify-20260930` is left, with no "以 reviews 为准".
  - Deduped: the MA list, "关闭终端会停止服务", and "JSON = sole source".
  - Merged 框旁备注 into a new 「图表与工具」 list.
  - The Windows block is 1 line; the 规则匹配 section is a short pointer.
  - New section 「研究资料与样本」.
- **规则匹配使用说明.md:**
  - Step 1 now says the top 「匹配复核」 toggle.
  - Step 5's long 重点/辅助 paragraph is cut to one paragraph about 「规则依赖」 labels.
  - Codex → AI.
  - The handoff section now opens with "full research requirements are in `prompts/research_review.md`; only matching-specific points here" (honours AGENTS.md).
- **Rule-format docs:**
  - The quality-flag paragraph is kept once, in `RULE_FORMAT.md` ("## Quality flag interpretation (shared by all rule formats)").
  - `PROCESS_RULE_FORMAT.md` and `EVOLUTION_RULE_FORMAT.md` now link to it.
- Checks:
  - 0 broken relative links across the research-ui .md files.
  - Python discover OK (11 skipped), HTTP runner OK, JS 14/14.
- Still untouched: `AGENTS.md`, `prompts/*`, `DYNAMIC_MA_FORMAT.md`.
