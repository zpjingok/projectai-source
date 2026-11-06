# 2026-11-06 — Discussion: a Claude module inside the workbench + UI review (no building yet)

## What ZPJ wants
1. Bring the HTML pages Claude made into the workbench (`research-ui/`). He judges and scores Claude's results there and talks with Claude about them there, instead of in many `runs/` folders.
   - He can also redraw. Example: Claude says enter at bar X, he thinks the bar before is better.
2. Something Claude found that he never drew, and he likes it → 落档 (file it as a sample).
3. Review the current workbench layout for improvements.
- ZPJ: **discuss first, don't build.**

## What already exists (found in code)
- **匹配复核 (rule-match review):**
  - Import a rule JSON → scan → click a hit → the chart jumps to frozen data.
  - Mark 符合 / 不符合 / 不确定 / 待复核 and add per-box notes.
  - `collectMatchBtn` turns a hit into a manual sample (frozen data + revision).
  - Code: `research-ui/matching_store.py`, guide `research-ui/规则匹配使用说明.md`.
- **每日审美复核:** `static/aesthetic.html` + `aesthetic/`. It's a blind like/dislike review with "在研究台中精修" (refine in the workbench) and undo (U).
- **The gap:** rules must be whitelisted declarative JSON (`RULE_FORMAT.md`, `research.rule/v1`). Claude's research can't be written that way: Python, `kit.py`, whole-shape types, co-movement. That's why Claude kept making standalone HTML pages.
- `static/app.js` is 456 KB. ZPJ's rule (2026-11-06): don't split it as a whole; a new big feature goes in its own module file, like `live-monitor.js`.

## Claude's proposal (not decided)
- New module "Claude 提案":
  - Claude delivers a **candidate list JSON** of precomputed points. Each point has: contract, TF, bar time, direction, proposed entry bar, stop, type, reasons.
  - It does **not** deliver rules. The workbench only shows the points and collects his verdicts. Research code stays in `runs/`.
- Per candidate: verdict + note, a "move the entry bar" click, and 落档 (reuse the existing collect / frozen-data flow).
- Verdicts save to disk, so Claude reads them directly. No more Copy → paste into chat.
- Optional:
  - blind mode: hide Claude's reasons until he gives a verdict;
  - silent random controls (true / lookalike-false / miss diagnostics).
- Reading pages go in a 图鉴 / reading tab, not a review queue: 37 `process_types.html`, 29 `k_templates.html`, 24 `ma20_slope.html`.
- Review pages become the core of the module: 24 `entry_anatomy.html`, 38 `label_b.html` / `label_batch2.html`.

## UI review status
- Couldn't screenshot: the sandbox blocks localhost connections and headless Chrome. The temporary preview server and the cloned data were removed.
- The review is from code only:
  - 4-column grid (226px contracts | chart | splitter | right pane)
  - a crowded chart toolbar (~20 brush buttons, shown by purpose)
  - a right pane holding many nested `<details>`
- → Asked ZPJ for 1–2 screenshots.

## Open questions for ZPJ
- Score scale (3 levels vs 1–5).
- Proposals live under each STR-V2 strategy, or in their own place.
- Blind mode / random controls: yes or no.

## Next step
- ZPJ answers the questions and sends screenshots → Claude writes a short phased plan → build only on his go.
