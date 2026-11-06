# Run 38 — ZPJ's words on Type B turned into measurable MA dynamics + a labeling page (not a backtest)

ZPJ 2026-11-06 judged 6 Type-B charts from run 37 (see `../2026-11-06_37_sample_process_types_claude/zpj_feedback_20261106.json`). He says the MA relations are dynamic, not fixed; Claude induces them.
- 15 direction-adjusted quantities at the drawn bar (bars ≤ t):
  - MA20/35/60 turning, MA20+MA35 sync turn, MA20 bending
  - zero-velocity drag of MA20, MA10 lead over MA20
  - MA20 resilience during the counter-move
  - MA35–MA60 vacuum position and size, MA60 speed-up
  - counter wick, distance from MA20, MA20−MA35 gap and its change
- Each → percentile vs ordinary in-trend bars of the same chart and direction, per run-37 type.
- `label_b.html`: 20 more Type-B entries (none of the 6, one per move within the set; charts end at the drawn bar, no numbers). Good / doubtful / bad buttons, optional note, Copy → paste into chat. Marks are kept in browser storage.
- ZPJ's marks on 19 of the 20 charts (S-0024 skipped): `zpj_labels_20261106.json` (his words kept).
  - `labels_check.py` → `labels_check.json`: 25 marks in total (14 good / 11 doubtful or bad).
  - Result: the 3 hints read off the first 6 marks **did not hold** on the 19 new ones. AUC 0.48 (MA10 ahead of MA20), 0.30 (counter wick, reversed), 0.51 (distance from MA20).
  - Exploratory best on all 25: MA20−MA35 gap at entry (AUC 0.77; good +0.80u vs not +0.23u) and the pullback low vs MA60 (0.64; good +0.65u vs +0.19u). Picked out of 23 quantities, so these are candidates only.
- `study.py` → `results.json` + `REPORT.md` + `label_b.html`. About 35 s.
  `cd /Users/zpjing/Downloads/ProjectAI/S_Research && .venv/bin/python -B -W ignore e08_backtest/runs/2026-11-06_38_b_type_dynamics_claude/study.py`
